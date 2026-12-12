"""文件功能：验证 Renderer 结构化日志配置、脱敏输出以及访问日志/第三方客户端降噪行为。"""

from __future__ import annotations

import io
import json
import logging
import sys

from wp_renderer.config import RendererSettings
from wp_renderer.logging_config import (
    RendererJsonLineFormatter,
    _MANAGED_HANDLER_ATTR,
    configure_renderer_logging,
)


def _cleanup_managed_handlers(root_logger: logging.Logger) -> None:
    """移除测试期挂载的托管 handler，避免污染其它用例。"""

    for handler in list(root_logger.handlers):
        if getattr(handler, _MANAGED_HANDLER_ATTR, False):
            root_logger.removeHandler(handler)


def test_renderer_json_formatter_emits_contract_and_redacts_secrets() -> None:
    """JSON formatter 应输出 renderer 服务契约字段并脱敏凭据。"""

    record = logging.LogRecord(
        "wp_renderer.demo",
        logging.INFO,
        __file__,
        12,
        "Authorization=Bearer secret-token-value-123456",
        (),
        None,
    )
    record.event = "renderer.demo"  # type: ignore[attr-defined]
    line = RendererJsonLineFormatter().format(record)
    payload = json.loads(line)

    assert payload["service"] == "renderer"
    assert payload["module"] == "wp_renderer.demo"
    assert payload["event"] == "renderer.demo"
    assert "secret-token-value-123456" not in payload["message"]
    assert "Bearer [redacted]" in payload["message"]


def test_configure_renderer_logging_outputs_app_logs_and_silences_access_logs(monkeypatch) -> None:
    """configure_renderer_logging 应输出 wp_renderer INFO 日志并静音 uvicorn.access 与 httpx。"""

    root_logger = logging.getLogger()
    saved_root_level = root_logger.level
    saved_levels = {
        name: logging.getLogger(name).level
        for name in ("uvicorn", "uvicorn.error", "uvicorn.asgi", "uvicorn.access", "httpx", "httpcore")
    }
    saved_access_propagate = logging.getLogger("uvicorn.access").propagate
    buffer = io.StringIO()
    monkeypatch.setattr(sys, "stdout", buffer)
    try:
        settings = RendererSettings(
            render_service_credential="unit-test-strong-secret-key",
            log_level="INFO",
            log_format="json",
        )
        configure_renderer_logging(settings)

        logging.getLogger("wp_renderer.main").info(
            "Renderer 执行服务已启动。",
            extra={"event": "renderer.started"},
        )
        logging.getLogger("uvicorn.access").info('127.0.0.1 - "GET /internal/render/v1/capabilities HTTP/1.1" 200 OK')
        logging.getLogger("httpx").info("HTTP Request: GET http://127.0.0.1:7400/readyz")

        lines = [line for line in buffer.getvalue().splitlines() if line.strip()]
        assert len(lines) == 1
        payload = json.loads(lines[0])
        assert payload["service"] == "renderer"
        assert payload["event"] == "renderer.started"
        assert logging.getLogger("uvicorn.access").level == logging.WARNING
        assert logging.getLogger("uvicorn.access").propagate is False
        assert logging.getLogger("httpx").level == logging.WARNING
        assert logging.getLogger("httpcore").level == logging.WARNING
    finally:
        _cleanup_managed_handlers(root_logger)
        root_logger.setLevel(saved_root_level)
        for name, level in saved_levels.items():
            logging.getLogger(name).setLevel(level)
        logging.getLogger("uvicorn.access").propagate = saved_access_propagate
