"""文件功能：识别和格式化数据库连接类异常，输出可排查且不泄露凭据的日志。"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as SQLAlchemyTimeoutError


class DatabaseConnectivityError(RuntimeError):
    """表示 Backend 当前无法建立或复用数据库连接。"""


_CONNECTION_KEYWORDS = (
    "connection refused",
    "connect call failed",
    "could not connect",
    "could not translate host name",
    "name or service not known",
    "nodename nor servname",
    "server closed the connection",
    "temporary failure in name resolution",
    "too many connections",
)
_TIMEOUT_KEYWORDS = (
    "connection timed out",
    "connect timed out",
    "connect timeout",
    "timed out",
)


def is_pool_timeout(error: BaseException) -> bool:
    """按 SQLAlchemy 的 QueuePool 错误码识别取连接超时，避免误判驱动和 SQL 超时。"""

    return isinstance(error, SQLAlchemyTimeoutError) and error.code == "3o7r"


def is_database_connectivity_error(error: BaseException) -> bool:
    """判断异常是否属于数据库连接不可用，避免把普通 SQL 语法错误误报为连库问题。"""

    if isinstance(error, DatabaseConnectivityError) or is_pool_timeout(error):
        return True
    if not isinstance(error, SQLAlchemyError):
        return False

    if bool(getattr(error, "connection_invalidated", False)):
        return True

    if any(isinstance(item, (ConnectionError, TimeoutError, OSError)) for item in _iter_exception_chain(error)):
        return True

    normalized = _collect_exception_text(error).lower()
    return any(keyword in normalized for keyword in (*_CONNECTION_KEYWORDS, *_TIMEOUT_KEYWORDS))


def format_database_connectivity_error(error: BaseException, database_url: str, *, phase: str) -> str:
    """生成数据库连接错误日志；输入原始异常和 URL，输出隐藏敏感信息后的中文说明。"""

    target = describe_database_target(database_url)
    if is_pool_timeout(error):
        return (
            f"{phase}数据库连接池等待超时（QueuePool）；目标={target}。"
            "请检查并发请求、嵌套会话及跨文件或网络操作持有的连接。"
        )
    reason = "数据库连接超时" if is_database_timeout_error(error) else "数据库连接失败"
    detail = _summarize_error(error)
    return (
        f"{phase}{reason}：{detail}；目标={target}。"
        "请检查 DATABASE_URL、数据库服务状态、容器网络/防火墙，以及 DATABASE_CONNECT_TIMEOUT_SECONDS 配置。"
    )


def is_database_timeout_error(error: BaseException) -> bool:
    """识别数据库连接超时，用于在日志中区分超时和拒绝连接等故障。"""

    if any(type(item).__name__.lower().endswith("timeouterror") for item in _iter_exception_chain(error)):
        return True
    normalized = _collect_exception_text(error).lower()
    return any(keyword in normalized for keyword in _TIMEOUT_KEYWORDS)


SQLITE_BUSY_ERROR_CODE = 5
SQLITE_LOCKED_ERROR_CODE = 6
SQLITE_LOCK_MESSAGES = ("database is locked", "database table is locked")
# PostgreSQL 可重试写冲突
_PG_RETRYABLE_SQLSTATES = frozenset({"40P01", "40001"})


def detect_transient_write_conflict(error: BaseException) -> bool:
    """判断写冲突/序列化失败是否可短暂退避后重试；命中时打点一次。

    SQLite：BUSY/LOCKED（错误码 5/6 或锁消息子串）。
    PostgreSQL：deadlock_detected(40P01) / serialization_failure(40001)。
    打点是本函数的既定副作用，调用方不要重复记录。
    """

    matched = False
    if isinstance(error, OperationalError):
        original = getattr(error, "orig", None)
        pg_code = getattr(original, "pgcode", None) or getattr(error, "pgcode", None)
        sqlite_error_code = getattr(original, "sqlite_errorcode", None)
        matched = (isinstance(pg_code, str) and pg_code in _PG_RETRYABLE_SQLSTATES) or (
            isinstance(sqlite_error_code, int)
            and sqlite_error_code & 0xFF in {SQLITE_BUSY_ERROR_CODE, SQLITE_LOCKED_ERROR_CODE}
        )
    if not matched:
        message = _collect_exception_text(error).lower()
        matched = any(fragment in message for fragment in SQLITE_LOCK_MESSAGES)
    if matched:
        from app.db import metrics as write_path_metrics

        write_path_metrics.record_write_conflict()
    return matched


def describe_database_target(database_url: str) -> str:
    """从数据库 URL 提取非敏感目标信息，避免日志打印用户名、密码或完整连接串。"""

    try:
        url = make_url(database_url)
    except Exception:  # noqa: BLE001
        return "driver=<无法解析> host=<无法解析> port=<无法解析> database=<无法解析>"

    if url.drivername.startswith("sqlite"):
        return f"driver={url.drivername} database={url.database or ':memory:'}"

    host = url.host or "<未配置>"
    port = str(url.port or "<默认>")
    database = url.database or "<未配置>"
    return f"driver={url.drivername} host={host} port={port} database={database}"


def _iter_exception_chain(error: BaseException) -> Iterable[BaseException]:
    """遍历异常链，兼容 SQLAlchemy 对底层驱动异常的包装方式。"""

    pending: list[BaseException] = [error]
    visited: set[int] = set()
    while pending:
        current = pending.pop(0)
        if id(current) in visited:
            continue
        visited.add(id(current))
        yield current
        for related in (current.__cause__, current.__context__, getattr(current, "orig", None)):
            if isinstance(related, BaseException) and id(related) not in visited:
                pending.append(related)


def _collect_exception_text(error: BaseException) -> str:
    """合并异常链中的类名和文本，供连接错误关键字匹配使用。"""

    return " ".join(f"{type(item).__name__}: {item}" for item in _iter_exception_chain(error))


def _summarize_error(error: BaseException) -> str:
    """取异常链中最靠近驱动层的一段信息，控制单条日志长度。"""

    chain = list(_iter_exception_chain(error))
    leaf = chain[-1] if chain else error
    text = str(leaf).strip() or type(leaf).__name__
    collapsed = " ".join(text.split())
    if len(collapsed) > 240:
        return f"{collapsed[:237]}..."
    return collapsed
