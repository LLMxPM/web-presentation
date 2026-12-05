"""文件功能：验证 Pydantic AI 工具装配层对平台工具上下文和返回值的处理。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from jsonschema import Draft202012Validator
from pydantic import ValidationError
from pydantic_ai import Agent
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.models.test import TestModel
from pydantic_ai.tools import DeferredToolRequests, Tool
from pydantic_ai.usage import RequestUsage

from app.core.exceptions import AppException
from app.ai.platform_tools import AgentToolContext, AgentToolResult, agent_tool
from app.ai.pydantic_runner import _requirement_from_deferred, _safe_messages
from app.ai.pydantic_tools import (
    AgentToolDeps,
    _is_recoverable_tool_exception,
    _recoverable_tool_error_hint,
    _safe_tool_result,
    _wrap_platform_tool,
    build_pydantic_tools,
)
from app.ai.session_facade_pydantic import _build_continue_message_history, _build_deferred_results
from app.ai.tool_specs import AGENT_COORDINATOR_AGENT_ID
from app.ai.agent.runtime_context import AgentRuntimeContext
from app.ai.tools.generic.business_tools import build_generic_business_tools
from app.ai.tools.visual.generate_image import build_generate_image_tool
from app.schemas.agent import AgentScopeContext
from app.services.image_generation.registry import get_image_model_spec


def test_external_enqueue_timeout_should_be_recoverable_by_parent_model() -> None:
    """入队短超时应作为结构化工具结果回灌，而不是直接终止整个Run。"""

    error = AppException(
        status_code=503,
        code="AI_EXTERNAL_TASK_ENQUEUE_TIMEOUT",
        detail="后台任务入队超时。",
    )

    assert _is_recoverable_tool_exception(error) is True
    assert "先查询目标实体" in _recoverable_tool_error_hint(error.code)


def test_pydantic_tool_bridge_should_expose_tool_instructions_in_description() -> None:
    """Pydantic Tool 说明应包含平台工具使用提示，确保模型实际可见细则。"""

    @agent_tool(show_result=False)
    def guided_tool(run_context: AgentToolContext, name: str) -> AgentToolResult:
        """读取演示数据。"""

        _ = run_context
        return AgentToolResult(content=name)

    guided_tool.instructions = "必须先确认 name 来自工具结果或用户明确输入。"

    wrapped = _wrap_platform_tool(guided_tool)

    assert wrapped.description == "读取演示数据。\n\n工具使用提示：必须先确认 name 来自工具结果或用户明确输入。"
    assert wrapped.function.__doc__ == wrapped.description


def test_unified_visual_tool_should_not_require_content_model_image_input() -> None:
    """统一视觉工具应由独立图片理解模型处理像素，不依赖内容模型图片能力。"""

    current = SimpleNamespace(user=SimpleNamespace(id=1), backend_session_id="backend-session-1")
    scope = AgentScopeContext(scope_type="page", workspace_id=1, project_id=2, page_id=3)

    tools, deps = build_pydantic_tools(
        agent_id=AGENT_COORDINATOR_AGENT_ID,
        session_factory=None,  # type: ignore[arg-type]
        runtime_config=None,
        current=current,  # type: ignore[arg-type]
        scope=scope,
        session_id="session-1",
        run_id="run-1",
        supports_image_input=False,
    )

    assert "analyze_visuals" in {tool.name for tool in tools}
    assert deps.dependencies["model_supports_image_input"] is False


def test_pydantic_bridge_should_emit_flat_generic_tool_schemas() -> None:
    """最终交给 Pydantic AI 的通用工具 Schema 不得恢复根级 oneOf 或本地引用。"""

    generic_tools = build_generic_business_tools(None)  # type: ignore[arg-type]
    wrapped_tools = {
        tool.name: _wrap_platform_tool(tool)
        for tool in generic_tools
        if tool.name in {
            "list_entities",
            "get_entity",
            "create_entity",
            "update_entity",
            "archive_entity",
            "validate_entity",
            "execute_action",
        }
    }

    assert len(wrapped_tools) == 7
    for tool in wrapped_tools.values():
        schema = tool.function_schema.json_schema
        Draft202012Validator.check_schema(schema)
        assert schema["type"] == "object"
        assert schema["properties"]
        assert schema["additionalProperties"] is False
        assert "oneOf" not in schema
        assert "$defs" not in schema
        assert "$ref" not in str(schema)


def test_removed_resource_agent_should_not_build_runtime_tools() -> None:
    """已合并的资源助手 ID 不再构建独立运行时工具。"""

    current = SimpleNamespace(user=SimpleNamespace(id=1), backend_session_id="backend-session-1")
    scope = AgentScopeContext(scope_type="workspace", workspace_id=1)
    tools, deps = build_pydantic_tools(
        agent_id="resource-manager",
        session_factory=None,  # type: ignore[arg-type]
        runtime_config=None,
        current=current,  # type: ignore[arg-type]
        scope=scope,
        session_id="session-1",
        run_id="run-1",
        supports_image_input=False,
    )

    assert tools == []
    assert deps.dependencies["allowed_visual_input_types"] == []


def test_generate_image_schema_should_follow_bound_model_capabilities() -> None:
    """生图工具 Schema 应按绑定模型收窄，避免把其它供应商参数暴露给模型。"""

    current = SimpleNamespace(user=SimpleNamespace(id=1), backend_session_id="backend-session-1")
    scope = AgentScopeContext(scope_type="page", workspace_id=1, project_id=2, page_id=3)
    dashscope_model = get_image_model_spec("dashscope_image", "wan2.7-image-pro")

    tools, deps = build_pydantic_tools(
        agent_id=AGENT_COORDINATOR_AGENT_ID,
        session_factory=None,  # type: ignore[arg-type]
        runtime_config=None,
        current=current,  # type: ignore[arg-type]
        scope=scope,
        session_id="session-1",
        run_id="run-1",
        supports_image_input=False,
        image_generation_model=dashscope_model,
        image_generation_config_id=17,
    )

    generate_image = next(tool for tool in tools if tool.name == "generate_image")
    schema = generate_image.function_schema.json_schema
    properties = schema["properties"]

    assert "oneOf" not in schema
    assert "$defs" not in schema
    assert "quality" not in properties
    assert "mask_attachment_id" not in properties
    assert properties["resolution_tier"]["enum"] == ["auto", "standard", "high", "ultra"]
    assert any(item.get("type") == "array" for item in properties["tags"]["anyOf"])
    assert generate_image.max_retries == 3
    assert deps.dependencies["image_generation_config_id"] == 17


def test_generate_image_tags_should_accept_json_array_string_before_validation() -> None:
    """模型把 tags 数组序列化成字符串时应前置还原，非法普通字符串仍应拒绝。"""

    tool = _wrap_platform_tool(build_generate_image_tool(None))  # type: ignore[arg-type]
    validated = tool.function_schema.validator.validate_python({
        "operation": "generate",
        "prompt": "生成封面图",
        "tags": '["delivery", "cover", "illustration"]',
    })

    assert validated["tags"] == ["delivery", "cover", "illustration"]
    with pytest.raises(ValidationError):
        tool.function_schema.validator.validate_python({
            "operation": "generate",
            "prompt": "生成封面图",
            "tags": "delivery,cover",
        })


def test_tool_bridge_should_decode_repeated_json_container_arguments() -> None:
    """对象和数组参数被重复 JSON 序列化时应在 Schema 校验前还原。"""

    @agent_tool(show_result=False)
    def container_tool(
        run_context: AgentToolContext,
        filters: dict[str, object] | None = None,
        target_ids: list[int] | None = None,
    ) -> AgentToolResult:
        """返回已解析的容器参数。"""

        _ = run_context
        return AgentToolResult(content=str((filters, target_ids)))

    tool = _wrap_platform_tool(container_tool)
    validated = tool.function_schema.validator.validate_python({
        "filters": '"\\\"{\\\\\\\"project_id\\\\\\\": 52}\\\""',
        "target_ids": '"[1, 2, 3]"',
    })

    assert validated["filters"] == {"project_id": 52}
    assert validated["target_ids"] == [1, 2, 3]
    properties = tool.function_schema.json_schema["properties"]
    assert any(item.get("type") == "object" for item in properties["filters"]["anyOf"])
    assert any(item.get("type") == "array" for item in properties["target_ids"]["anyOf"])


def test_tool_bridge_should_not_decode_strings_inside_container() -> None:
    """兼容解析只处理参数根节点，不能改写源码或业务 JSON 文本。"""

    @agent_tool(show_result=False)
    def payload_tool(run_context: AgentToolContext, payload: dict[str, object]) -> AgentToolResult:
        """返回业务 payload。"""

        _ = run_context
        return AgentToolResult(content=str(payload))

    tool = _wrap_platform_tool(payload_tool)
    validated = tool.function_schema.validator.validate_python({
        "payload": '{"content":"{\\"project_id\\":52}","source":"<template>{}</template>"}',
    })

    assert validated["payload"] == {
        "content": '{"project_id":52}',
        "source": "<template>{}</template>",
    }


def test_platform_tools_should_allow_three_argument_retries() -> None:
    """普通平台工具应允许模型在参数校验失败后修正三次。"""

    @agent_tool(show_result=False)
    def query_tool(run_context: AgentToolContext, filters: dict[str, object]) -> AgentToolResult:
        """执行测试查询。"""

        _ = run_context
        return AgentToolResult(content=str(filters))

    assert _wrap_platform_tool(query_tool).max_retries == 3


@pytest.mark.asyncio
async def test_platform_tool_should_recover_after_repeated_invalid_arguments() -> None:
    """模型连续两次给出错误容器参数后，第三次修正应继续完成运行；事件与摘要均体现 1 次执行 + 2 次重试。"""

    from app.ai.history_compression_input import build_local_compression_input
    from app.ai.pydantic_event_projection import PydanticEventProjector

    executed_args: list[dict[str, object]] = []

    @agent_tool(show_result=False)
    def query_tool(run_context: AgentToolContext, filters: dict[str, object]) -> AgentToolResult:
        """执行测试查询。"""

        _ = run_context
        executed_args.append(dict(filters))
        return AgentToolResult(content=str(filters))

    request_count = 0

    async def model_func(messages: object, info: AgentInfo) -> ModelResponse:
        """前两轮输出非法参数，第三轮修正，收到非 retried 工具结果后结束。"""

        nonlocal request_count
        _ = info
        request_count += 1
        for message in reversed(messages):
            for part in getattr(message, "parts", []):
                if (
                    getattr(part, "part_kind", None) == "tool-return"
                    and getattr(part, "outcome", "success") != "retried"
                ):
                    return ModelResponse(
                        parts=[TextPart(content="查询完成")],
                        usage=RequestUsage(input_tokens=1, output_tokens=1),
                    )
        args = {"filters": "not-json"} if request_count < 3 else {"filters": {"project_id": 52}}
        return ModelResponse(
            parts=[ToolCallPart(tool_name="query_tool", args=args, tool_call_id=f"tool-{request_count}")],
            usage=RequestUsage(input_tokens=1, output_tokens=1),
        )

    async def stream_func(messages: object, info: AgentInfo):  # noqa: ANN202
        """流式入口：驱动 agent.iter() 产出真实 FunctionToolCallEvent(args_valid)。"""

        import json

        response = await model_func(messages, info)
        for index, part in enumerate(response.parts):
            if isinstance(part, TextPart):
                yield part.content
            elif isinstance(part, ToolCallPart):
                yield {
                    index: DeltaToolCall(
                        name=part.tool_name,
                        json_args=json.dumps(part.args, ensure_ascii=False),
                        tool_call_id=part.tool_call_id,
                    )
                }

    agent = Agent(
        FunctionModel(model_func, stream_function=stream_func),
        tools=[_wrap_platform_tool(query_tool)],
        deps_type=AgentToolDeps,
    )
    recorded_events: list[object] = []

    async def append_event(event: object) -> object:
        recorded_events.append(event)
        return event

    projector = PydanticEventProjector(run_id="run-1", session_id="session-1", append_event=append_event)  # type: ignore[arg-type]
    deps = AgentToolDeps(dependencies={"run_id": "run-1", "session_id": "session-1"})
    async with agent.iter("查询项目组件", deps=deps) as agent_run:
        async for node in agent_run:
            if agent.is_model_request_node(node) or agent.is_call_tools_node(node):
                async with node.stream(agent_run.ctx) as stream:
                    async for raw_event in stream:
                        await projector.handle_raw_event(raw_event)
        result = agent_run.result
        assert result is not None

    assert result.output == "查询完成"
    assert request_count == 4
    assert executed_args == [{"project_id": 52}]

    tool_events = [event for event in recorded_events if getattr(event, "event", "").startswith("tool.")]
    assert [(event.event, event.data.get("tool_call_id"), event.data.get("outcome")) for event in tool_events] == [  # type: ignore[attr-defined]
        ("tool.error", "tool-1", "retried"),
        ("tool.error", "tool-2", "retried"),
        ("tool.started", "tool-3", None),
        ("tool.completed", "tool-3", None),
    ]
    assert tool_events[0].data["status"] == "retry_required"  # type: ignore[attr-defined]
    assert tool_events[1].data["status"] == "retry_required"  # type: ignore[attr-defined]

    compression = build_local_compression_input(result.all_messages())
    interactions = [item for item in compression.payload["items"] if item["kind"] == "tool_interaction"]
    assert [(item["tool_call_id"], item["status"]) for item in interactions] == [
        ("tool-1", "retry_required"),
        ("tool-2", "retry_required"),
        ("tool-3", "returned"),
    ]

    # 也直接核对 FunctionToolCallEvent(args_valid=False/None) 不产生误导性的 tool.started。
    _ = (FunctionToolCallEvent, FunctionToolResultEvent, ToolReturnPart)


def test_generate_image_schema_should_keep_openai_quality_and_mask() -> None:
    """OpenAI 图片模型应继续披露其质量档位和蒙版编辑参数。"""

    current = SimpleNamespace(user=SimpleNamespace(id=1), backend_session_id="backend-session-1")
    scope = AgentScopeContext(scope_type="page", workspace_id=1, project_id=2, page_id=3)
    openai_model = get_image_model_spec("openai_image", "gpt-image-2")

    tools, _ = build_pydantic_tools(
        agent_id=AGENT_COORDINATOR_AGENT_ID,
        session_factory=None,  # type: ignore[arg-type]
        runtime_config=None,
        current=current,  # type: ignore[arg-type]
        scope=scope,
        session_id="session-1",
        run_id="run-1",
        supports_image_input=False,
        image_generation_model=openai_model,
    )

    generate_image = next(tool for tool in tools if tool.name == "generate_image")
    schema = generate_image.function_schema.json_schema
    properties = schema["properties"]

    assert "oneOf" not in schema
    assert "$defs" not in schema
    assert properties["quality"]["enum"] == ["auto", "low", "medium", "high"]
    assert "mask_attachment_id" in properties
    assert properties["resolution_tier"]["enum"] == ["auto", "standard"]
    reference_schema = properties["reference_attachment_ids"]
    assert any(item.get("minItems") == 1 for item in reference_schema["anyOf"])
    assert schema["required"] == ["operation", "prompt"]
    Draft202012Validator(schema).validate({"operation": "edit", "prompt": "编辑图片"})








def test_visual_model_failure_hint_should_prevent_identical_retry() -> None:
    """视觉模型失败提示应引导 Agent 降级分析，而不是原样重复调用。"""

    hint = _recoverable_tool_error_hint("AI_IMAGE_ANALYSIS_MODEL_FAILED")

    assert "不要使用相同参数立即重试" in hint
    assert "尚未完成图片像素验证" in hint


@pytest.mark.asyncio
async def test_pydantic_tool_bridge_should_serialize_namespace_result() -> None:
    """平台工具返回 SimpleNamespace 时，应转成 JSON 安全结构再交给 Pydantic AI。"""

    @agent_tool(show_result=False)
    def namespace_tool(run_context: AgentToolContext) -> SimpleNamespace:
        """返回测试工具常用的对象形态。"""

        _ = run_context
        return SimpleNamespace(ok=True, nested=SimpleNamespace(value=1))

    agent = Agent(
        TestModel(call_tools="all"),
        tools=[_wrap_platform_tool(namespace_tool)],
        deps_type=AgentToolDeps,
    )

    result = await agent.run("调用工具", deps=AgentToolDeps(dependencies={"run_id": "run-1", "session_id": "session-1"}))

    assert "namespace_tool" in str(result.output)


def test_safe_tool_result_should_keep_plain_platform_tool_result_content() -> None:
    """平台工具只有文本内容时应保留为文本，避免污染模型上下文。"""

    assert _safe_tool_result(AgentToolResult(content="页面源码内容")) == "页面源码内容"


@pytest.mark.asyncio
async def test_pydantic_tool_bridge_should_pass_platform_tool_context() -> None:
    """工具包装层应向平台工具传入包含 run/session/dependencies 的上下文。"""

    @agent_tool(show_result=False)
    def read_context_tool(run_context: AgentToolContext, name: str) -> AgentToolResult:
        """读取桥接上下文并返回文本。"""

        return AgentToolResult(content=f"{name}:{run_context.run_id}:{run_context.dependencies['session_id']}")

    async def model_func(messages: object, info: AgentInfo) -> ModelResponse:
        """第一次请求工具，工具返回后结束。"""

        _ = info
        for message in reversed(messages):
            for part in getattr(message, "parts", []):
                if getattr(part, "part_kind", None) == "tool-return":
                    return ModelResponse(parts=[TextPart(content=str(part.content))], usage=RequestUsage(input_tokens=1, output_tokens=1))
        return ModelResponse(
            parts=[ToolCallPart(tool_name="read_context_tool", args={"name": "demo"}, tool_call_id="tool-1")],
            usage=RequestUsage(input_tokens=1, output_tokens=1),
        )

    agent = Agent(
        FunctionModel(model_func),
        tools=[_wrap_platform_tool(read_context_tool)],
        deps_type=AgentToolDeps,
    )

    result = await agent.run("调用工具", deps=AgentToolDeps(dependencies={"run_id": "run-1", "session_id": "session-1"}))

    assert result.output == "demo:run-1:session-1"


@pytest.mark.asyncio
async def test_pydantic_tool_bridge_should_return_recoverable_app_exception_to_model() -> None:
    """可恢复业务异常应作为工具返回值交给模型，而不是中断整轮运行。"""

    @agent_tool(show_result=False)
    def read_unsupported_resource(run_context: AgentToolContext) -> dict[str, object]:
        """模拟读取到不可按文本读取的资源。"""

        _ = run_context
        raise AppException(
            status_code=400,
            code="ASSET_CONTENT_READ_UNSUPPORTED",
            detail="该资源不支持内容读取。",
            data={"field": "asset_id"},
        )

    async def model_func(messages: object, info: AgentInfo) -> ModelResponse:
        """首次请求工具，收到结构化错误后结束。"""

        _ = info
        for message in reversed(messages):
            for part in getattr(message, "parts", []):
                if getattr(part, "part_kind", None) == "tool-return":
                    content = part.content
                    return ModelResponse(
                        parts=[TextPart(content=f"{content['error']['code']}:{content['data']['field']}")],
                        usage=RequestUsage(input_tokens=1, output_tokens=1),
                    )
        return ModelResponse(
            parts=[ToolCallPart(tool_name="read_unsupported_resource", args={}, tool_call_id="tool-1")],
            usage=RequestUsage(input_tokens=1, output_tokens=1),
        )

    agent = Agent(
        FunctionModel(model_func),
        tools=[_wrap_platform_tool(read_unsupported_resource)],
        deps_type=AgentToolDeps,
    )

    result = await agent.run("读取资源", deps=AgentToolDeps(dependencies={"run_id": "run-1", "session_id": "session-1"}))

    assert result.output == "ASSET_CONTENT_READ_UNSUPPORTED:asset_id"


@pytest.mark.asyncio
async def test_pydantic_tool_bridge_should_return_screenshot_failure_to_model() -> None:
    """页面截图失败应作为可恢复工具错误返回模型，避免直接终止 run。"""

    @agent_tool(show_result=False)
    def read_page_screenshot(run_context: AgentToolContext) -> dict[str, object]:
        """模拟截图服务超时。"""

        _ = run_context
        raise AppException(
            status_code=502,
            code="RENDER_BROWSER_LOST",
            detail="渲染执行进程中断：Renderer 执行超时。",
        )

    async def model_func(messages: object, info: AgentInfo) -> ModelResponse:
        """首次请求截图，收到结构化错误后结束。"""

        _ = info
        for message in reversed(messages):
            for part in getattr(message, "parts", []):
                if getattr(part, "part_kind", None) == "tool-return":
                    content = part.content
                    return ModelResponse(
                        parts=[TextPart(content=content["error"]["code"])],
                        usage=RequestUsage(input_tokens=1, output_tokens=1),
                    )
        return ModelResponse(
            parts=[ToolCallPart(tool_name="read_page_screenshot", args={}, tool_call_id="tool-shot-1")],
            usage=RequestUsage(input_tokens=1, output_tokens=1),
        )

    agent = Agent(
        FunctionModel(model_func),
        tools=[_wrap_platform_tool(read_page_screenshot)],
        deps_type=AgentToolDeps,
    )

    result = await agent.run("读取页面截图", deps=AgentToolDeps(dependencies={"run_id": "run-1", "session_id": "session-1"}))

    assert result.output == "RENDER_BROWSER_LOST"


def test_deferred_ask_user_should_build_feedback_requirement() -> None:
    """ask_user 的 deferred call 应转成前端可渲染的用户反馈 requirement。"""

    requests = DeferredToolRequests(
        calls=[
            ToolCallPart(
                tool_name="ask_user",
                args={
                    "questions": [
                        {
                            "question": "需要采用哪种布局？",
                            "options": [{"label": "紧凑"}, {"label": "宽松"}],
                        }
                    ]
                },
                tool_call_id="tool-feedback-1",
            )
        ],
        metadata={"tool-feedback-1": {"source": "unit-test"}},
    )

    requirement = _requirement_from_deferred(requests, run_id="run-1", session_id="session-1")

    assert requirement.kind == "user_feedback"
    assert requirement.tool_name == "ask_user"
    assert requirement.user_feedback_schema[0]["question"] == "需要采用哪种布局？"
    assert requirement.tool_execution["requires_user_input"] is True
    assert requirement.tool_execution["deferred_metadata"] == {"tool-feedback-1": {"source": "unit-test"}}


def test_deferred_page_mutations_should_build_one_external_batch_requirement() -> None:
    """同一模型步骤的多个页面写 call 应聚合为无需用户确认的 external_job。"""

    requests = DeferredToolRequests(
        calls=[
            ToolCallPart(
                tool_name="create_project_page",
                args='{"title":"封面","page_content":"<template />"}',
                tool_call_id="tool-page-1",
            ),
            ToolCallPart(
                tool_name="apply_page_edits",
                args={"page_id": 2, "base_version_no": 1, "edits": []},
                tool_call_id="tool-page-2",
            ),
        ],
        metadata={
            "tool-page-1": {"kind": "page_mutation", "batch_id": "batch-1", "job_id": "job-1"},
            "tool-page-2": {"kind": "page_mutation", "batch_id": "batch-1", "job_id": "job-2"},
        },
    )

    requirement = _requirement_from_deferred(requests, run_id="run-1", session_id="session-1")

    assert requirement.kind == "external_job"
    assert requirement.note == "正在后台处理 2 个页面变更任务。"
    assert requirement.tool_execution["batch_ids"] == ["batch-1"]
    assert [item["tool_call_id"] for item in requirement.tool_execution["tool_calls"]] == ["tool-page-1", "tool-page-2"]
    assert requirement.tool_execution["tool_calls"][0]["tool_args"]["title"] == "封面"


def test_deferred_component_mutation_should_use_external_batch_identifier() -> None:
    """纯组件重任务应保留统一Batch ID，避免Requirement退化为调用ID命名。"""

    requests = DeferredToolRequests(
        calls=[
            ToolCallPart(
                tool_name="update_entity",
                args={"resource_type": "component", "target_id": 9},
                tool_call_id="tool-component-1",
            )
        ],
        metadata={
            "tool-component-1": {
                "kind": "component_mutation",
                "external_batch_id": "external-batch-component-1",
                "external_task_id": "external-task-component-1",
            }
        },
    )

    requirement = _requirement_from_deferred(requests, run_id="run-1", session_id="session-1")

    assert requirement.id == "requirement-external-batch-component-1"
    assert requirement.tool_execution["batch_ids"] == ["external-batch-component-1"]
    assert requirement.tool_execution["external_job_kinds"] == ["component_mutation"]


def test_mixed_deferred_page_mutation_should_fail_fast() -> None:
    """页面写入与用户确认 deferred 混用时应直接失败，避免 Job 永远等不到 waiting_external。"""

    requests = DeferredToolRequests(
        calls=[
            ToolCallPart(
                tool_name="create_project_page",
                args={"title": "封面", "page_content": "<template />"},
                tool_call_id="tool-page-1",
            ),
            ToolCallPart(
                tool_name="ask_user",
                args={"questions": []},
                tool_call_id="tool-feedback-1",
            ),
        ],
        metadata={"tool-page-1": {"kind": "page_mutation", "batch_id": "batch-1", "job_id": "job-1"}},
    )

    with pytest.raises(AppException) as exc_info:
        _requirement_from_deferred(requests, run_id="run-1", session_id="session-1")

    assert exc_info.value.code == "AI_PAGE_MUTATION_MIXED_DEFERRED_CALLS"


def test_pydantic_page_mutation_tool_should_be_sequential() -> None:
    """重资源页面写工具必须把 sequential 透传给 Pydantic AI。"""

    @agent_tool(show_result=False, sequential=True)
    def write_page(run_context: AgentToolContext) -> dict[str, bool]:
        """模拟页面写入工具。"""

        _ = run_context
        return {"ok": True}

    wrapped = _wrap_platform_tool(write_page)

    assert wrapped.sequential is True


def test_deferred_ask_user_without_question_should_fail_fast() -> None:
    """ask_user 参数没有 question 字段时不应进入前端无法提交的暂停态。"""

    requests = DeferredToolRequests(
        calls=[
            ToolCallPart(
                tool_name="ask_user",
                args={
                    "questions": [
                        {
                            "title": "你想放在哪个位置？",
                            "options": [{"label": "第一页之后"}],
                        }
                    ]
                },
                tool_call_id="tool-feedback-1",
            )
        ],
        metadata={},
    )

    with pytest.raises(AppException) as exc_info:
        _requirement_from_deferred(requests, run_id="run-1", session_id="session-1")

    assert exc_info.value.code == "AI_ASK_USER_SCHEMA_INVALID"


def test_user_feedback_continue_should_return_call_result_without_tool_approval() -> None:
    """继续 ask_user 暂停运行时，应把用户答案作为工具返回值交还给 Pydantic AI。"""

    results = _build_deferred_results(
        requirement_tool_call_id="tool-feedback-1",
        decision="confirm",
        note=None,
        tool_execution={
            "tool_name": "ask_user",
            "tool_args": {
                "questions": [
                    {
                        "question": "需要采用哪种布局？",
                        "options": [{"label": "紧凑"}, {"label": "宽松"}],
                    }
                ]
            },
        },
        feedback_selections=[{"question": "需要采用哪种布局？", "selected_label": "紧凑"}],
    )

    assert results.approvals == {}
    assert results.calls["tool-feedback-1"] == 'User feedback received: [{"question": "需要采用哪种布局？", "selected": ["紧凑"]}]'


def test_user_feedback_continue_should_keep_custom_answer_display_marker() -> None:
    """ask_user 自定义回答应保留用户补充标记，供前端回放时识别为纯答案。"""

    results = _build_deferred_results(
        requirement_tool_call_id="tool-feedback-1",
        decision="confirm",
        note=None,
        tool_execution={
            "tool_name": "ask_user",
            "tool_args": {
                "questions": [
                    {
                        "question": "视觉风格倾向是什么？",
                        "options": [{"label": "极简"}],
                    }
                ]
            },
        },
        feedback_selections=[{"question": "视觉风格倾向是什么？", "selected_label": None, "custom_text": "保留当前图标风格"}],
    )

    assert results.calls["tool-feedback-1"] == (
        'User feedback received: [{"question": "视觉风格倾向是什么？", "selected": ["用户补充：保留当前图标风格"]}]'
    )


@pytest.mark.asyncio
async def test_safe_messages_should_serialize_pydantic_ai_message_history() -> None:
    """Pydantic AI 消息对象不是 Pydantic model，应通过官方 TypeAdapter 序列化。"""

    async def model_func(messages: object, info: AgentInfo) -> ModelResponse:
        """返回简单文本，产生标准 Pydantic AI 历史消息。"""

        _ = messages, info
        return ModelResponse(parts=[TextPart(content="ok")], usage=RequestUsage(input_tokens=1, output_tokens=1))

    result = await Agent(FunctionModel(model_func)).run("hello")

    dumped = _safe_messages(result)

    assert [item["kind"] for item in dumped] == ["request", "response"]
    assert dumped[0]["parts"][0]["part_kind"] == "user-prompt"
    assert dumped[1]["parts"][0]["part_kind"] == "text"


def test_continue_message_history_should_rebuild_minimal_history_when_empty() -> None:
    """历史为空的旧暂停 run 应能用用户输入和 tool call 重建继续上下文。"""

    history = _build_continue_message_history(
        run_model_message_history=[],
        run_input_payload={"message": "请调整路由"},
        run_id="run-1",
        tool_execution={
            "tool_name": "update_project_route_tree",
            "tool_call_id": "tool-1",
            "tool_args": {"routes": []},
        },
    )

    assert len(history) == 2
    assert history[0].parts[0].content == "请调整路由"
    assert history[1].parts[0].tool_name == "update_project_route_tree"
    assert history[1].parts[0].tool_call_id == "tool-1"


def test_continue_message_history_should_inject_focus_only_when_rebuilding_empty_history() -> None:
    """旧的空历史续跑兜底应补一次用户上下文，已有历史由调用方直接复用。"""

    history = _build_continue_message_history(
        run_model_message_history=[],
        run_input_payload={"message": "请调整路由"},
        run_id="run-focus-1",
        tool_execution={"tool_name": "update_project_route_tree", "tool_call_id": "tool-focus-1"},
        runtime_context=AgentRuntimeContext(scope_type="page", workspace_id=1, project_id=2, source="test"),
    )

    content = history[0].parts[0].content
    assert isinstance(content, str)
    assert content.count("<application_context>") == 1
    assert content.endswith("用户消息：\n请调整路由")


@pytest.mark.asyncio
async def test_rebuilt_continue_history_should_work_with_deferred_approval() -> None:
    """重建的最小历史应能被 Pydantic AI 用于提交确认结果。"""

    async def approved_tool(x: int) -> str:
        """模拟需要用户确认的写入工具。"""

        return f"tool {x}"

    async def model_func(messages: object, info: AgentInfo) -> ModelResponse:
        """首次请求确认工具，收到工具返回后结束。"""

        _ = info
        for message in reversed(messages):
            for part in getattr(message, "parts", []):
                if getattr(part, "part_kind", None) == "tool-return":
                    return ModelResponse(parts=[TextPart(content=f"done {part.content}")], usage=RequestUsage(input_tokens=1, output_tokens=1))
        return ModelResponse(
            parts=[ToolCallPart(tool_name="approved_tool", args={"x": 1}, tool_call_id="tool-1")],
            usage=RequestUsage(input_tokens=1, output_tokens=1),
        )

    agent = Agent(
        FunctionModel(model_func),
        tools=[Tool(approved_tool, requires_approval=True)],
        output_type=[str, DeferredToolRequests],
    )
    first = await agent.run("hi")
    assert isinstance(first.output, DeferredToolRequests)
    history = _build_continue_message_history(
        run_model_message_history=[],
        run_input_payload={"message": "hi"},
        run_id="run-1",
        tool_execution={"tool_name": "approved_tool", "tool_call_id": "tool-1", "tool_args": {"x": 1}},
    )
    results = _build_deferred_results(
        requirement_tool_call_id="tool-1",
        decision="confirm",
        note=None,
        tool_execution={"tool_name": "approved_tool"},
        feedback_selections=[],
    )

    second = await agent.run("", message_history=history, deferred_tool_results=results)

    assert second.output == "done tool 1"
