"""文件功能：验证视觉工具目录、轻量附件上下文与通用 deferred requirement 契约。"""

from types import SimpleNamespace

import pytest
from pydantic_ai import DeferredToolRequests
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import BinaryContent, ToolCallPart

from app.ai.message_history import replace_agent_image_refs_with_placeholders
from app.ai.model_protocols import CHAT_PROTOCOL_REGISTRY, get_chat_protocol_spec
from app.ai.pydantic_runner import _requirement_from_deferred
from app.ai.session_facade_pydantic import AgentSessionFacade, _build_user_prompt
from app.ai.tool_specs import (
    build_agent_tools_from_group_specs,
    get_agent_tool_spec,
    list_agent_tool_specs,
    list_runtime_disclosure_groups,
)
from app.services.image_understanding_service import (
    _SYSTEM_PROMPT,
    ImageUnderstandingInput,
    ImageUnderstandingItem,
    ImageUnderstandingOutput,
    ImageUnderstandingService,
    _model_failure_detail,
)
from app.services.image_generation.registry import get_image_provider_spec


def test_analyze_visuals_spec_should_require_concrete_style_definition() -> None:
    """图片理解指令说明必须阻止只引用工作空间私有名称的风格核对。"""

    spec = get_agent_tool_spec("agent-coordinator", "analyze_visuals")
    assert spec is not None
    instructions = spec.default_instructions or ""
    assert "不知道对话历史和工作空间私有名称" in instructions
    assert "必须先查询主题色板" in instructions
    assert "不得只引用名称" in instructions


def test_analyze_visuals_spec_should_treat_screenshot_page_numbers_as_capture_snapshot() -> None:
    """页面截图身份已不含路由目录：模型不得据截图页码反推源码，再烘死页码常量。"""

    spec = get_agent_tool_spec("agent-coordinator", "analyze_visuals")
    assert spec is not None
    instructions = spec.default_instructions or ""
    assert "页码、总页数和目录文字是捕获时快照" in instructions
    assert "不得据截图页码反推源码有误" in instructions
    assert "捕获时的快照值" in (spec.response_notes or "")


def test_image_understanding_prompt_should_forbid_ungrounded_style_confirmation() -> None:
    """图片理解系统提示必须禁止对缺少定义的具名风格做出验证结论。"""

    assert "不得声称已验证该风格" in _SYSTEM_PROMPT
    assert "把缺少定义写入 warnings" in _SYSTEM_PROMPT


def test_visual_tools_are_unified_agent_single_source_specs() -> None:
    """只有统一内容助手披露视觉工具，旧助手 ID 不再拥有目录。"""

    keys = {item.key for item in list_agent_tool_specs("agent-coordinator")}
    assert {"analyze_visuals", "generate_image"}.issubset(keys)
    assert list_agent_tool_specs("resource-manager") == ()
    assert list_agent_tool_specs("component-manager") == ()
    assert get_agent_tool_spec("component-manager", "analyze_visuals") is None
    assert get_agent_tool_spec("component-manager", "generate_image") is None
    generation_spec = get_agent_tool_spec("agent-coordinator", "generate_image")
    assert generation_spec is not None
    assert (
        generation_spec.response_example["attachments"][0]["promotion_status"]
        == "promoted"
    )
    assert generation_spec.response_example["deleted_assets"] == []


def test_visual_tools_use_independent_disclosure_groups_and_slot_filtering() -> None:
    """两个视觉工具必须独立披露，并可由各自槽位单独从本轮工具列表移除。"""

    assert list_runtime_disclosure_groups("agent-coordinator", "analyze_visuals") == ("image_analysis",)
    assert list_runtime_disclosure_groups("agent-coordinator", "generate_image") == ("image_generation",)

    analysis_only = build_agent_tools_from_group_specs(
        agent_id="agent-coordinator",
        session_factory=lambda: None,  # type: ignore[arg-type,return-value]
        unavailable_group_keys={"image_generation"},
    )
    generation_only = build_agent_tools_from_group_specs(
        agent_id="agent-coordinator",
        session_factory=lambda: None,  # type: ignore[arg-type,return-value]
        unavailable_group_keys={"image_analysis"},
    )
    assert "analyze_visuals" in {item.name for item in analysis_only}
    assert "generate_image" not in {item.name for item in analysis_only}
    assert "generate_image" in {item.name for item in generation_only}
    assert "analyze_visuals" not in {item.name for item in generation_only}


@pytest.mark.asyncio
async def test_visual_slot_availability_filters_groups_independently(monkeypatch) -> None:
    """内容助手应按两个槽位分别裁剪工具，且 external job 续跑保留原工具定义。"""

    class FakeRuntimeService:
        session = object()
        user_id = 1
        user_role = "workspace_user"

        async def get_slot_binding_lookup(self):  # noqa: ANN201
            return {"image_understanding": SimpleNamespace(binding_ready=True)}

    class FakeImageConfigService:
        def __init__(self, session, *, user_id, user_role):  # noqa: ANN001, ANN003
            assert session is FakeRuntimeService.session
            assert user_id == 1
            assert user_role == "workspace_user"

        async def get_binding(self):  # noqa: ANN201
            return SimpleNamespace(binding_ready=False)

    monkeypatch.setattr("app.ai.visual_tool_runtime.AiImageConfigService", FakeImageConfigService)
    facade = object.__new__(AgentSessionFacade)
    monkeypatch.setattr(facade, "_chat_runtime_service", lambda: FakeRuntimeService())

    unavailable = await facade._resolve_unavailable_visual_tool_groups("agent-coordinator")
    resource_unavailable = await facade._resolve_unavailable_visual_tool_groups("resource-manager")
    component_unavailable = await facade._resolve_unavailable_visual_tool_groups("component-manager")
    retained = await facade._resolve_unavailable_visual_tool_groups(
        "agent-coordinator",
        retained_tool_names=frozenset({"generate_image"}),
    )

    assert unavailable == frozenset({"image_generation"})
    assert resource_unavailable == frozenset()
    assert component_unavailable == frozenset()
    assert retained == frozenset()


@pytest.mark.asyncio
async def test_visual_tool_runtime_should_resolve_bound_image_model_once(monkeypatch) -> None:
    """视觉工具运行态应同时返回可见性、模型能力和同轮执行配置 ID。"""

    class FakeRuntimeService:
        session = object()
        user_id = 1
        user_role = "workspace_user"

        async def get_slot_binding_lookup(self):  # noqa: ANN201
            return {"image_understanding": SimpleNamespace(binding_ready=True)}

    class FakeImageConfigService:
        def __init__(self, session, *, user_id, user_role):  # noqa: ANN001, ANN003
            pass

        async def get_binding(self):  # noqa: ANN201
            return SimpleNamespace(binding_ready=True, model_config_id=17)

        async def _model(self, row_id, *, selectable=False):  # noqa: ANN001
            assert row_id == 17
            assert selectable is True
            return SimpleNamespace(
                model_id="wan2.7-image-pro",
                provider_config=SimpleNamespace(provider_key="dashscope_image"),
            )

    monkeypatch.setattr("app.ai.visual_tool_runtime.AiImageConfigService", FakeImageConfigService)
    facade = object.__new__(AgentSessionFacade)
    monkeypatch.setattr(facade, "_chat_runtime_service", lambda: FakeRuntimeService())

    unavailable, model, config_id = await facade._resolve_visual_tool_runtime("agent-coordinator")

    assert unavailable == frozenset()
    assert model is not None
    assert model.model_id == "wan2.7-image-pro"
    assert config_id == 17


def test_image_provider_catalog_is_separated_from_chat_provider() -> None:
    """Chat 协议注册表与图片供应商应使用独立 key 域。"""

    chat_protocol = get_chat_protocol_spec("openai_chat")
    image_provider = get_image_provider_spec("openai_image")
    assert chat_protocol is not None
    assert image_provider.default_model_id == "gpt-image-2"
    assert image_provider.adapter_path.endswith(".OpenAiImageGenerationAdapter")
    assert image_provider.models[0].model_id == "gpt-image-2"
    assert image_provider.models[0].supports_mask is True
    assert "openai_image" not in CHAT_PROTOCOL_REGISTRY

    openrouter_image = get_image_provider_spec("openrouter_image")
    assert openrouter_image.default_base_url == "https://openrouter.ai/api/v1"
    assert openrouter_image.adapter_path.endswith(".OpenRouterImageGenerationAdapter")
    assert len(openrouter_image.models) == 8
    assert all(item.supports_mask is False for item in openrouter_image.models)


def test_content_prompt_only_contains_lightweight_attachment_metadata() -> None:
    """内容模型输入只包含附件元数据，不得出现对象 key、bytes 或 URL。"""

    attachment = SimpleNamespace(
        id=7,
        original_name="reference.png",
        content_type="image/png",
        file_size=1234,
        width=1024,
        height=768,
        storage_key="secret/local/reference.png",
        model_url="https://example.test/signed",
    )
    prompt = _build_user_prompt("比较版式", [attachment])

    assert "attachment_id=7" in prompt
    assert "reference.png" in prompt
    assert "secret/local" not in prompt
    assert "https://" not in prompt


def test_image_generation_deferred_call_builds_external_job_requirement() -> None:
    """图片任务应进入无需用户确认的通用 external_job requirement。"""

    requests = DeferredToolRequests(
        calls=[ToolCallPart(tool_name="generate_image", args={"prompt": "hero"}, tool_call_id="tool-image-1")],
        metadata={"tool-image-1": {"kind": "image_generation", "job_id": "ai-image-job-1"}},
    )
    requirement = _requirement_from_deferred(requests, run_id="run-1", session_id="session-1")

    assert requirement.kind == "external_job"
    assert requirement.tool_execution["job_ids"] == ["ai-image-job-1"]
    assert requirement.tool_execution["requires_user_input"] is False


def test_historical_image_ref_becomes_text_placeholder() -> None:
    """历史图片引用必须转换为文本占位而不是重新水合像素。"""

    value = [{"kind": "agent-image-ref", "attachment_id": 9, "original_name": "old.png"}]
    assert replace_agent_image_refs_with_placeholders(value) == ["[图片引用：old.png]"]


@pytest.mark.asyncio
async def test_image_understanding_service_uses_one_shot_request_and_injects_source(monkeypatch) -> None:
    """图片理解服务应隔离历史，并由平台注入可信来源和尺寸。"""
    model_config = SimpleNamespace(
        id=3,
        name="视觉模型",
        model_id="gpt-4.1-mini",
        provider_key="openai",
        protocol_key="openai_chat",
    )
    captured: dict[str, object] = {}

    class FakeAnalyzer:
        def __init__(self, model, **kwargs):  # noqa: ANN001, ANN003
            captured["model"] = model
            captured["agent_kwargs"] = kwargs

        async def run(self, parts, **kwargs):  # noqa: ANN001, ANN003
            captured["parts"] = parts
            captured["run_kwargs"] = kwargs
            return SimpleNamespace(
                output=ImageUnderstandingOutput(
                    summary="一张横向图片",
                    items=[ImageUnderstandingItem(input_index=0, description="蓝色横幅")],
                )
            )

    async def fake_bound_config(self, slot):  # noqa: ANN001
        assert slot == "image_understanding"
        return model_config

    captured_resolve_kwargs: list[dict[str, object]] = []

    def fake_resolve_model_settings(self, config, **kwargs):  # noqa: ANN001, ANN003
        captured_resolve_kwargs.append(dict(kwargs))
        return {"max_tokens": 1024, "thinking": False, "temperature": 0.1}

    monkeypatch.setattr("app.services.image_understanding_service.AiChatRuntimeService.resolve_bound_model", fake_bound_config)
    monkeypatch.setattr("app.services.image_understanding_service.PydanticLlmModelResolver.resolve_model", lambda self, config: "vision-model")
    monkeypatch.setattr("app.services.image_understanding_service.PydanticLlmModelResolver.resolve_model_settings", fake_resolve_model_settings)
    monkeypatch.setattr("app.services.image_understanding_service.Agent", FakeAnalyzer)

    result = await ImageUnderstandingService(object(), user_id=1).analyze(  # type: ignore[arg-type]
        inputs=[ImageUnderstandingInput(
            source={"source_type": "attachment", "attachment_id": 7},
            content=b"local-image-bytes",
            content_type="image/png",
            width=640,
            height=360,
        )],
        instruction="描述图片",
        analysis_type="general",
        detail="auto",
    )

    assert captured["model"] == "vision-model"
    assert captured_resolve_kwargs == [{"purpose": "image_understanding"}]
    assert captured["run_kwargs"]["model_settings"] == {"max_tokens": 1024, "thinking": False, "temperature": 0.1}
    assert "message_history" not in captured["run_kwargs"]
    assert any(isinstance(part, BinaryContent) and part.data == b"local-image-bytes" for part in captured["parts"])
    assert result["items"][0]["source"] == {"source_type": "attachment", "attachment_id": 7}
    assert result["items"][0]["dimensions"] == {"width": 640, "height": 360}
    assert result["items"][0]["aspect_ratio"] == "16:9"


def test_dashscope_image_understanding_disables_thinking_via_unified_resolver() -> None:
    """DashScope 视觉结构化输出通过统一 model_settings 装配层写入 enable_thinking=False，而非调用侧补丁。"""

    from app.ai.chat_model_types import ResolvedChatModel
    from app.ai.model_budget import derive_model_run_budget
    from app.ai.pydantic_model_resolver import PydanticLlmModelResolver

    model_config = ResolvedChatModel(
        id=3,
        scope="personal",
        name="Qwen-VL",
        status="active",
        provider_config_id=5,
        provider_config_name="DashScope",
        provider_key="alibaba-cn",
        provider_name="Alibaba CN",
        provider_status="active",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        api_key_ciphertext=None,
        model_id="qwen3-vl-plus",
        protocol_key="alibaba_openai_compatible",
        catalog_version="v1",
        capability={"supports_tool_call": True, "supports_image_input": True, "supports_reasoning": True},
        advanced_config={},
        budget=derive_model_run_budget(128_000, provider_output_limit=64_000),
    )

    settings = PydanticLlmModelResolver().resolve_model_settings(model_config, purpose="image_understanding")

    assert settings == {
        "max_tokens": 32_768,
        "temperature": 0.1,
        "extra_body": {"enable_thinking": False},
    }


def test_image_understanding_failure_detail_classifies_dashscope_bad_request() -> None:
    """DashScope 400 应返回模型能力提示，且不暴露供应商响应正文。"""

    exc = ModelHTTPError(
        status_code=400,
        model_name="qwen3.7-plus",
        body={"message": "sensitive upstream detail"},
    )

    detail = _model_failure_detail(exc, protocol_key="alibaba_openai_compatible")

    assert "图片输入与结构化输出" in detail
    assert "sensitive upstream detail" not in detail
