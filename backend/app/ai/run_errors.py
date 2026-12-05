"""文件功能：归一化智能体运行异常，优先按 Pydantic AI 公开异常分类并避免暴露底层连接细节。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic_ai.exceptions import (
    ContentFilterError,
    IncompleteToolCall,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelContextWindowExceededError,
    ModelFeatureUnsupportedError,
    ModelHTTPError,
    ModelNotFoundError,
    ModelOverloadedError,
    ModelQuotaExceededError,
    ModelRateLimitError,
    ModelRequestRejectedError,
    ModelRequestTimeout,
    ModelSchemaTooComplexError,
    ModelServerError,
    ModelTimeoutError,
    ModelUnavailableError,
    OutputTokenLimitExceeded,
    RunTimedOut,
    ToolRetryError,
    UnexpectedModelBehavior,
)

from app.ai.pydantic_event_projection import MessageHistorySerializationError

STREAM_INTERRUPTED_MESSAGE = (
    "模型连接中断，本次输出没有完整返回。已保留当前对话进度，请重试；"
    "如果连续出现，请降低单次任务复杂度或调整模型输出上限。"
)
AUTH_FAILED_MESSAGE = "模型服务鉴权失败，请前往 AI 设置检查当前供应商连接的 API Key 或访问权限。"
CONTENT_FILTERED_MESSAGE = "模型输出因触发内容安全策略被拦截，请调整提示内容后重试。"
CONTEXT_LIMIT_MESSAGE = "当前会话上下文超过模型可用窗口，请压缩历史或新建会话后重试。"
MODEL_NOT_FOUND_MESSAGE = "模型服务未找到目标模型，请在 AI 设置中核对模型 ID 与目录状态。"
REQUEST_REJECTED_MESSAGE = "模型服务拒绝了本次请求，请检查当前模型名称、模型能力和高级参数配置。"
RATE_LIMITED_MESSAGE = "模型服务当前繁忙或触发限流，请稍后重试。"
PAYMENT_REQUIRED_MESSAGE = "模型服务余额或额度不足，请检查当前供应商账号的计费状态、余额或用量额度。"
UPSTREAM_UNAVAILABLE_MESSAGE = "模型服务暂时不可用或过载，请稍后重试。"
TIMEOUT_MESSAGE = "模型服务响应超时，本次运行已停止。请稍后重试，或把任务拆成更小的步骤。"
OUTPUT_LIMIT_EXCEEDED_MESSAGE = "模型单次输出达到长度上限并被截断，请简化单步输出要求或分步执行。"
GENERIC_RUN_FAILED_MESSAGE = "智能体运行中断，请稍后重试。若多次出现，请检查当前模型配置和网络连接。"
TOOL_ARGUMENT_RETRIES_EXHAUSTED_MESSAGE = (
    "工具参数连续校验失败，系统已尝试兼容常见 JSON 编码。请重试；如果连续出现，请简化任务或调整模型。"
)
MODEL_OUTPUT_VALIDATION_FAILED_MESSAGE = "模型输出连续未满足运行要求，请重试或调整当前模型配置。"
HISTORY_SERIALIZATION_FAILED_MESSAGE = "智能体消息历史序列化失败，本次进度未覆盖写入，请重试。"


@dataclass(frozen=True)
class AgentRunFailure:
    """描述一次可展示给用户的智能体运行失败。"""

    code: str
    message: str
    raw_message: str


def build_agent_error_log_extra(
    error: BaseException,
    *,
    event: str,
    error_code: str,
    user_error_message: str | None = None,
    raw_error_message: str | None = None,
    **context: Any,
) -> dict[str, Any]:
    """构建智能体错误日志字段，保留原始异常链并附带业务定位上下文。"""

    return {
        "event": event,
        **context,
        "error_code": error_code,
        "user_error_message": user_error_message,
        "raw_error_type": type(error).__name__,
        "raw_error_module": type(error).__module__,
        "raw_error_message": raw_error_message if raw_error_message is not None else _raw_error_message(error),
        "raw_error_chain": _error_chain(error),
    }


def normalize_agent_run_exception(
    error: BaseException,
    *,
    fallback_code: str,
    fallback_message: str = GENERIC_RUN_FAILED_MESSAGE,
) -> AgentRunFailure:
    """优先依据 Pydantic AI 2.78 公开异常分类，再辅以 HTTP 状态与文本特征兜底。"""

    raw_message = _raw_error_message(error)
    normalized = raw_message.lower()

    if isinstance(error, MessageHistorySerializationError):
        return AgentRunFailure(
            code="AI_MESSAGE_HISTORY_SERIALIZATION_FAILED",
            message=HISTORY_SERIALIZATION_FAILED_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, ToolRetryError):
        return AgentRunFailure(
            code="AI_TOOL_ARGUMENT_RETRIES_EXHAUSTED",
            message=TOOL_ARGUMENT_RETRIES_EXHAUSTED_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, ContentFilterError):
        return AgentRunFailure(
            code="AI_MODEL_CONTENT_FILTERED",
            message=CONTENT_FILTERED_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, (IncompleteToolCall, OutputTokenLimitExceeded)):
        return AgentRunFailure(
            code="AI_MODEL_OUTPUT_LIMIT_EXCEEDED",
            message=OUTPUT_LIMIT_EXCEEDED_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, ModelAuthenticationError):
        return AgentRunFailure(
            code="AI_MODEL_AUTH_FAILED",
            message=AUTH_FAILED_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, ModelQuotaExceededError):
        return AgentRunFailure(
            code="AI_MODEL_PAYMENT_REQUIRED",
            message=PAYMENT_REQUIRED_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, ModelRateLimitError):
        return AgentRunFailure(
            code="AI_MODEL_RATE_LIMITED",
            message=RATE_LIMITED_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, ModelContextWindowExceededError):
        return AgentRunFailure(
            code="AI_CONTEXT_LIMIT_EXCEEDED",
            message=CONTEXT_LIMIT_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, ModelNotFoundError):
        return AgentRunFailure(
            code="AI_MODEL_NOT_FOUND",
            message=MODEL_NOT_FOUND_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, (ModelFeatureUnsupportedError, ModelSchemaTooComplexError, ModelRequestRejectedError)):
        return AgentRunFailure(
            code="AI_MODEL_REQUEST_REJECTED",
            message=REQUEST_REJECTED_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, (ModelTimeoutError, ModelRequestTimeout, RunTimedOut)):
        return AgentRunFailure(
            code="AI_MODEL_TIMEOUT",
            message=TIMEOUT_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, ModelConnectionError):
        return AgentRunFailure(
            code="AI_MODEL_STREAM_INTERRUPTED",
            message=STREAM_INTERRUPTED_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, (ModelOverloadedError, ModelUnavailableError, ModelServerError)):
        return AgentRunFailure(
            code="AI_MODEL_UNAVAILABLE",
            message=UPSTREAM_UNAVAILABLE_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, ModelHTTPError):
        return _classify_http_status(error.status_code, raw_message=raw_message, fallback_code=fallback_code, fallback_message=fallback_message)

    if isinstance(error, UnexpectedModelBehavior) and "exceeded max retries count" in normalized and "tool " in normalized:
        return AgentRunFailure(
            code="AI_TOOL_ARGUMENT_RETRIES_EXHAUSTED",
            message=TOOL_ARGUMENT_RETRIES_EXHAUSTED_MESSAGE,
            raw_message=raw_message,
        )
    if isinstance(error, UnexpectedModelBehavior) and "maximum retries" in normalized and "output validation" in normalized:
        return AgentRunFailure(
            code="AI_MODEL_OUTPUT_VALIDATION_FAILED",
            message=MODEL_OUTPUT_VALIDATION_FAILED_MESSAGE,
            raw_message=raw_message,
        )
    if _contains_any(normalized, ("incomplete chunked read", "peer closed connection", "remote protocol error", "server disconnected")):
        return AgentRunFailure(
            code="AI_MODEL_STREAM_INTERRUPTED",
            message=STREAM_INTERRUPTED_MESSAGE,
            raw_message=raw_message,
        )
    if _contains_any(normalized, ("read timeout", "timed out", "timeout")):
        return AgentRunFailure(code="AI_MODEL_TIMEOUT", message=TIMEOUT_MESSAGE, raw_message=raw_message)
    if "status_code: 429" in normalized or "rate limit" in normalized:
        return AgentRunFailure(code="AI_MODEL_RATE_LIMITED", message=RATE_LIMITED_MESSAGE, raw_message=raw_message)
    if _contains_any(normalized, ("status_code: 402", "error code: 402", "payment required", "insufficient balance")):
        return AgentRunFailure(
            code="AI_MODEL_PAYMENT_REQUIRED",
            message=PAYMENT_REQUIRED_MESSAGE,
            raw_message=raw_message,
        )
    if "status_code: 400" in normalized or "invalid_request_error" in normalized:
        return AgentRunFailure(
            code="AI_MODEL_REQUEST_REJECTED",
            message=REQUEST_REJECTED_MESSAGE,
            raw_message=raw_message,
        )
    return AgentRunFailure(
        code=fallback_code,
        message=fallback_message,
        raw_message=raw_message,
    )


def _classify_http_status(
    status_code: int,
    *,
    raw_message: str,
    fallback_code: str,
    fallback_message: str,
) -> AgentRunFailure:
    """按未进一步子分类的 ModelHTTPError 状态码给出稳定业务错误码。"""

    if status_code in {401, 403}:
        return AgentRunFailure(code="AI_MODEL_AUTH_FAILED", message=AUTH_FAILED_MESSAGE, raw_message=raw_message)
    if status_code == 402:
        return AgentRunFailure(code="AI_MODEL_PAYMENT_REQUIRED", message=PAYMENT_REQUIRED_MESSAGE, raw_message=raw_message)
    if status_code == 404:
        return AgentRunFailure(code="AI_MODEL_NOT_FOUND", message=MODEL_NOT_FOUND_MESSAGE, raw_message=raw_message)
    if status_code == 429:
        return AgentRunFailure(code="AI_MODEL_RATE_LIMITED", message=RATE_LIMITED_MESSAGE, raw_message=raw_message)
    if 400 <= status_code < 500:
        return AgentRunFailure(code="AI_MODEL_REQUEST_REJECTED", message=REQUEST_REJECTED_MESSAGE, raw_message=raw_message)
    if status_code >= 500:
        return AgentRunFailure(code="AI_MODEL_UNAVAILABLE", message=UPSTREAM_UNAVAILABLE_MESSAGE, raw_message=raw_message)
    return AgentRunFailure(code=fallback_code, message=fallback_message, raw_message=raw_message)


def _contains_any(value: str, patterns: tuple[str, ...]) -> bool:
    """判断字符串是否命中任一错误特征。"""

    return any(pattern in value for pattern in patterns)


def _raw_error_message(error: BaseException) -> str:
    """提取异常原始消息；空消息时使用异常类名兜底，便于日志检索。"""

    return str(error).strip() or type(error).__name__


def _error_chain(error: BaseException) -> list[dict[str, str]]:
    """展开异常 cause/context 链路，避免只看到最外层兜底异常。"""

    chain: list[dict[str, str]] = []
    visited: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in visited and len(chain) < 8:
        visited.add(id(current))
        chain.append(
            {
                "type": type(current).__name__,
                "module": type(current).__module__,
                "message": _raw_error_message(current),
            }
        )
        if current.__cause__ is not None:
            current = current.__cause__
            continue
        if current.__suppress_context__:
            break
        current = current.__context__
    return chain
