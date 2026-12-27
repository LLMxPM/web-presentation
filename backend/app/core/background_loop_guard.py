"""文件功能：为 Backend 后台轮询循环提供连续异常指数退避与重复错误日志节流能力。"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from app.db.errors import (
    format_database_connectivity_error,
    is_database_connectivity_error,
    is_pool_timeout,
)
from app.db.session import pool_timeout_log_fields


class BackgroundLoopErrorGuard:
    """管理单个后台轮询循环的连续异常退避、日志去重和恢复摘要输出。"""

    def __init__(
        self,
        *,
        loop_name: str,
        base_interval: float,
        max_backoff: float = 30.0,
        log_repeat_interval: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.loop_name = loop_name
        self.base_interval = max(0.05, float(base_interval))
        self.max_backoff = max(self.base_interval, float(max_backoff))
        self.log_repeat_interval = max(0.0, float(log_repeat_interval))
        self._clock = clock
        self.consecutive_failures = 0
        self.suppressed_failures = 0
        self.last_signature: str | None = None
        self.last_logged_at: float | None = None

    def record_success(
        self,
        target_logger: logging.Logger,
        *,
        event: str,
        message: str,
        extra: dict[str, Any] | None = None,
    ) -> None:
        """在循环恢复正常后输出一次恢复摘要并重置连续失败状态。"""

        if self.consecutive_failures <= 0:
            return
        log_extra: dict[str, Any] = {
            "event": event,
            "loop_name": self.loop_name,
            "previous_failures": self.consecutive_failures,
            "suppressed_failures": self.suppressed_failures,
        }
        if extra:
            log_extra.update(extra)
        target_logger.info(message, extra=log_extra)
        self.consecutive_failures = 0
        self.suppressed_failures = 0
        self.last_signature = None
        self.last_logged_at = None

    def record_failure(
        self,
        target_logger: logging.Logger,
        exc: BaseException,
        *,
        event: str,
        message: str,
        extra: dict[str, Any] | None = None,
        database_url: str | None = None,
        log_traceback_on_first: bool = True,
        level: int = logging.ERROR,
    ) -> float:
        """记录单次循环失败，按指数退避返回休眠秒数并节流同类重复日志。"""

        self.consecutive_failures += 1
        backoff = self._compute_backoff()
        is_db_connectivity = is_database_connectivity_error(exc)
        signature = f"{int(is_db_connectivity)}:{type(exc).__name__}:{is_pool_timeout(exc)}"
        now = self._clock()
        is_first = self.consecutive_failures == 1
        signature_changed = signature != self.last_signature
        repeat_due = self.last_logged_at is None or (now - self.last_logged_at) >= self.log_repeat_interval

        if not (is_first or signature_changed or repeat_due):
            self.suppressed_failures += 1
            return backoff

        log_extra: dict[str, Any] = {
            "event": event,
            "loop_name": self.loop_name,
            "consecutive_failures": self.consecutive_failures,
            "suppressed_failures": self.suppressed_failures,
            "next_retry_seconds": round(backoff, 2),
            "error_type": type(exc).__name__,
        }
        if extra:
            log_extra.update(extra)

        if is_db_connectivity:
            if is_pool_timeout(exc):
                log_extra.update(pool_timeout_log_fields())
            summary = (
                format_database_connectivity_error(
                    exc,
                    database_url,
                    phase=f"{self.loop_name} 执行时",
                )
                if database_url
                else f"{self.loop_name} 数据库连接不可用：{type(exc).__name__}: {exc}"
            )
            target_logger.log(
                level,
                "%s（连续失败 %d 次，期间抑制 %d 条同类日志）",
                summary,
                self.consecutive_failures,
                self.suppressed_failures,
                extra=log_extra,
            )
        elif (is_first or signature_changed) and log_traceback_on_first:
            if level <= logging.WARNING:
                target_logger.log(level, "%s: %s", message, exc, exc_info=True, extra=log_extra)
            else:
                target_logger.exception(message, extra=log_extra)
        else:
            target_logger.log(
                level,
                "%s（持续失败 %d 次，期间抑制 %d 条同类日志）：%s: %s",
                message,
                self.consecutive_failures,
                self.suppressed_failures,
                type(exc).__name__,
                exc,
                extra=log_extra,
            )

        self.suppressed_failures = 0
        self.last_signature = signature
        self.last_logged_at = now
        return backoff

    def _compute_backoff(self) -> float:
        """按连续失败次数计算指数退避秒数并封顶。"""

        base = max(self.base_interval, 1.0)
        delay = base * (2 ** min(self.consecutive_failures - 1, 6))
        return min(self.max_backoff, delay)
