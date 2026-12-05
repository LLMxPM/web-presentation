"""文件功能：验证智能体运行异常归一化，避免向用户暴露底层模型连接错误。"""

from pydantic_ai.exceptions import (
    ContentFilterError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelContextWindowExceededError,
    ModelHTTPError,
    ModelNotFoundError,
    ModelOverloadedError,
    ModelQuotaExceededError,
    ModelRateLimitError,
    ModelRequestRejectedError,
    ModelTimeoutError,
    OutputTokenLimitExceeded,
    ToolRetryError,
    UnexpectedModelBehavior,
)
from pydantic_ai.messages import ToolReturnPart

from app.ai.pydantic_event_projection import MessageHistorySerializationError
from app.ai.run_errors import build_agent_error_log_extra, normalize_agent_run_exception


def test_normalize_agent_run_exception_should_hide_chunked_read_detail() -> None:
    """chunked read 中断应转成模型连接中断提示。"""

    failure = normalize_agent_run_exception(
        RuntimeError("peer closed connection without sending complete message body (incomplete chunked read)"),
        fallback_code="AI_RUN_FAILED",
    )

    assert failure.code == "AI_MODEL_STREAM_INTERRUPTED"
    assert "模型连接中断" in failure.message
    assert "incomplete chunked read" not in failure.message
    assert "incomplete chunked read" in failure.raw_message


def test_normalize_agent_run_exception_should_map_invalid_request() -> None:
    """供应商 400 错误应提示检查模型配置。"""

    failure = normalize_agent_run_exception(
        RuntimeError("status_code: 400, body: {'code': 'invalid_request_error'}"),
        fallback_code="AI_RUN_FAILED",
    )

    assert failure.code == "AI_MODEL_REQUEST_REJECTED"
    assert "模型服务拒绝" in failure.message


def test_normalize_agent_run_exception_should_map_payment_required() -> None:
    """供应商 402 错误应提示检查余额或额度。"""

    failure = normalize_agent_run_exception(
        RuntimeError("Error code: 402 - {'error': {'message': 'Payment Required'}}"),
        fallback_code="AI_RUN_FAILED",
    )

    assert failure.code == "AI_MODEL_PAYMENT_REQUIRED"
    assert "余额或额度不足" in failure.message
    assert "Payment Required" in failure.raw_message


def test_normalize_agent_run_exception_should_map_tool_argument_retry_exhaustion() -> None:
    """工具参数重试耗尽应提示修正任务或模型，而不是误报网络错误。"""

    failure = normalize_agent_run_exception(
        UnexpectedModelBehavior("Tool 'list_entities' exceeded max retries count of 3"),
        fallback_code="AI_RUN_FAILED",
    )

    assert failure.code == "AI_TOOL_ARGUMENT_RETRIES_EXHAUSTED"
    assert "工具参数连续校验失败" in failure.message
    assert "网络" not in failure.message


def test_normalize_agent_run_exception_should_map_output_validation_retry_exhaustion() -> None:
    """最终输出校验耗尽应与工具参数错误和网络故障区分。"""

    failure = normalize_agent_run_exception(
        UnexpectedModelBehavior("Exceeded maximum retries (1) for output validation"),
        fallback_code="AI_RUN_FAILED",
    )

    assert failure.code == "AI_MODEL_OUTPUT_VALIDATION_FAILED"
    assert "模型输出连续未满足" in failure.message


def test_build_agent_error_log_extra_should_include_error_chain() -> None:
    """错误日志字段应包含原始异常类型、消息和 cause 链路。"""

    try:
        try:
            raise ValueError("provider rejected request")
        except ValueError as cause:
            raise RuntimeError("member runner failed") from cause
    except RuntimeError as exc:
        extra = build_agent_error_log_extra(
            exc,
            event="ai.member_run.exception",
            error_code="AI_MEMBER_RUN_FAILED",
            user_error_message="智能体运行中断",
            task_id="task-test",
        )

    assert extra["event"] == "ai.member_run.exception"
    assert extra["task_id"] == "task-test"
    assert extra["error_code"] == "AI_MEMBER_RUN_FAILED"
    assert extra["raw_error_type"] == "RuntimeError"
    assert extra["raw_error_message"] == "member runner failed"
    assert extra["raw_error_chain"] == [
        {"type": "RuntimeError", "module": "builtins", "message": "member runner failed"},
        {"type": "ValueError", "module": "builtins", "message": "provider rejected request"},
    ]


def test_normalize_agent_run_exception_should_prioritize_sdk_278_public_exceptions() -> None:
    """2.78 公开异常类应优先精确映射，不依赖字符串关键字猜测。"""

    cases = [
        (ModelAuthenticationError("gpt-5", "bad api key"), "AI_MODEL_AUTH_FAILED"),
        (ModelQuotaExceededError("gpt-5", "quota"), "AI_MODEL_PAYMENT_REQUIRED"),
        (ModelRateLimitError("gpt-5", "slow down"), "AI_MODEL_RATE_LIMITED"),
        (ModelContextWindowExceededError("gpt-5", "too long"), "AI_CONTEXT_LIMIT_EXCEEDED"),
        (ModelNotFoundError("gpt-5", "missing model"), "AI_MODEL_NOT_FOUND"),
        (ModelRequestRejectedError("gpt-5", "rejected"), "AI_MODEL_REQUEST_REJECTED"),
        (ModelTimeoutError("gpt-5", "timed out"), "AI_MODEL_TIMEOUT"),
        (ModelConnectionError("gpt-5", "conn reset"), "AI_MODEL_STREAM_INTERRUPTED"),
        (ModelOverloadedError("gpt-5", "busy"), "AI_MODEL_UNAVAILABLE"),
        (ContentFilterError("blocked"), "AI_MODEL_CONTENT_FILTERED"),
        (OutputTokenLimitExceeded("truncated"), "AI_MODEL_OUTPUT_LIMIT_EXCEEDED"),
        (ToolRetryError(ToolReturnPart(tool_name="t", content="bad", tool_call_id="c1", outcome="retried")), "AI_TOOL_ARGUMENT_RETRIES_EXHAUSTED"),
        (MessageHistorySerializationError("boom"), "AI_MESSAGE_HISTORY_SERIALIZATION_FAILED"),
        (ModelHTTPError(status_code=401, model_name="gpt-5", body={}), "AI_MODEL_AUTH_FAILED"),
    ]
    for exc, expected_code in cases:
        failure = normalize_agent_run_exception(exc, fallback_code="AI_RUN_FAILED")
        assert failure.code == expected_code
