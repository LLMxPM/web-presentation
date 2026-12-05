"""文件功能：验证原生 Anthropic Messages 协议接入、混合网关 /v1 映射、默认缓存、Usage 明细与 Trace 脱敏。"""

from __future__ import annotations

import json
from pathlib import Path

import httpx2
import pytest
from pydantic_ai import Agent
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.providers.anthropic import AnthropicProvider

from app.ai.chat_model_types import ResolvedChatModel
from app.ai.context_usage import usage_snapshot_from_value
from app.ai.llm_http_trace import build_llm_http_trace_client
from app.ai.model_budget import derive_model_run_budget
from app.ai.model_protocols import adapt_catalog_base_url, resolve_effective_endpoint
from app.ai.pydantic_model_resolver import PydanticLlmModelResolver
from app.ai.secret_cipher import LlmSecretCipher
from app.core.config import get_settings
from app.schemas.model_config import ReasoningPolicy


def test_anthropic_endpoint_suffix_mapping_and_purpose_settings() -> None:
    """核对跟随模式下 /v1 剥离、fixed 原值透传、模型 ID 保留及按用途设置缓存与低推理。"""

    resolver = PydanticLlmModelResolver()
    encrypted_key = LlmSecretCipher().encrypt("sk-ant-test")

    # 1. 官方跟随默认：剥离目录尾部 /v1 并保留官方直连标记。
    official_endpoint = resolve_effective_endpoint(
        provider_key="anthropic",
        protocol_key="anthropic_messages",
        endpoint_mode="follow_default",
        fixed_base_url=None,
        provider_catalog_api_url="https://api.anthropic.com/v1",
        has_api_key=True,
        credential_origin="https://api.anthropic.com",
    )
    assert official_endpoint.base_url == "https://api.anthropic.com"
    assert official_endpoint.is_official_direct is True
    assert adapt_catalog_base_url("https://api.anthropic.com/v1/v1", "anthropic_messages") == "https://api.anthropic.com/v1"

    # 2. 混合网关（opencode / ofox）：模型级 provider.api 剥离单个 /v1，保留原模型名，is_official_direct=False。
    hybrid_endpoint = resolve_effective_endpoint(
        provider_key="opencode",
        protocol_key="anthropic_messages",
        endpoint_mode="follow_default",
        fixed_base_url=None,
        provider_catalog_api_url="https://opencode.ai/zen/v1",
        model_catalog_api_url="https://opencode.ai/zen/v1",
        has_api_key=True,
        credential_origin="https://opencode.ai",
    )
    assert hybrid_endpoint.base_url == "https://opencode.ai/zen"
    assert hybrid_endpoint.endpoint_source == "model_catalog"
    assert hybrid_endpoint.is_official_direct is False

    # 3. 固定地址模式：原值透传，绝不剥离 /v1。
    fixed_endpoint = resolve_effective_endpoint(
        provider_key="ofox",
        protocol_key="anthropic_messages",
        endpoint_mode="fixed",
        fixed_base_url="https://custom.ofox.proxy/prefix/v1",
        provider_catalog_api_url="https://ofox.ai/v1",
    )
    assert fixed_endpoint.base_url == "https://custom.ofox.proxy/prefix/v1"
    assert fixed_endpoint.is_official_direct is False

    official_config = ResolvedChatModel(
        id=1,
        scope="personal",
        name="Claude Sonnet",
        status="active",
        provider_config_id=10,
        provider_config_name="Anthropic",
        provider_key="anthropic",
        provider_name="Anthropic",
        provider_status="active",
        base_url=official_endpoint.base_url,
        api_key_ciphertext=encrypted_key,
        model_id="claude-sonnet-4-6",
        protocol_key="anthropic_messages",
        catalog_version="v1",
        capability={
            "supports_tool_call": True,
            "supports_reasoning": True,
            "reasoning_options": {"types": ["toggle", "effort"], "effort": ["low", "high"]},
        },
        advanced_config={},
        budget=derive_model_run_budget(200_000, provider_output_limit=16_000),
        reasoning=ReasoningPolicy(mode="effort", value="high"),
        endpoint_mode="follow_default",
        endpoint_origin=official_endpoint.endpoint_origin,
        is_official_direct=official_endpoint.is_official_direct,
        catalog_endpoint_source=official_endpoint.endpoint_source,
    )
    gateway_config = ResolvedChatModel(
        id=2,
        scope="personal",
        name="Ofox Claude",
        status="active",
        provider_config_id=11,
        provider_config_name="Ofox",
        provider_key="opencode",
        provider_name="OpenCode",
        provider_status="active",
        base_url=hybrid_endpoint.base_url,
        api_key_ciphertext=encrypted_key,
        model_id="anthropic/claude-opus-4.8",
        protocol_key="anthropic_messages",
        catalog_version="v1",
        capability={"supports_tool_call": True, "supports_reasoning": True},
        advanced_config={},
        budget=derive_model_run_budget(200_000, provider_output_limit=16_000),
        reasoning=ReasoningPolicy(mode="auto"),
        endpoint_mode="follow_default",
        endpoint_origin=hybrid_endpoint.endpoint_origin,
        is_official_direct=hybrid_endpoint.is_official_direct,
        catalog_endpoint_source=hybrid_endpoint.endpoint_source,
    )

    assert resolver.resolve_model_settings(official_config, purpose="chat") == {
        "max_tokens": 16_000,
        "thinking": "high",
        "cache": True,
    }
    assert resolver.resolve_model_settings(gateway_config, purpose="chat") == {
        "max_tokens": 16_000,
    }
    assert resolver.resolve_model_settings(official_config, purpose="history_compression", max_tokens_override=2000) == {
        "max_tokens": 2000,
        "thinking": False,
    }
    assert resolver.resolve_model_settings(official_config, purpose="image_understanding") == {
        "max_tokens": 16_000,
        "temperature": 0.1,
        "thinking": False,
    }


@pytest.mark.asyncio
async def test_anthropic_mock_http_cache_tools_usage_and_hybrid_gateway_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """使用 mock httpx2 验证官方与混合网关路径、cache=True、工具闭环及缓存 usage 不重复累加。"""

    monkeypatch.setattr("pydantic_ai.models.ALLOW_MODEL_REQUESTS", True)
    resolver = PydanticLlmModelResolver()
    encrypted_key = LlmSecretCipher().encrypt("sk-ant-mock-secret")

    official_endpoint = resolve_effective_endpoint(
        provider_key="anthropic",
        protocol_key="anthropic_messages",
        endpoint_mode="follow_default",
        fixed_base_url=None,
        provider_catalog_api_url="https://api.anthropic.com/v1",
    )
    official_config = ResolvedChatModel(
        id=10,
        scope="personal",
        name="Claude",
        status="active",
        provider_config_id=10,
        provider_config_name="Anthropic",
        provider_key="anthropic",
        provider_name="Anthropic",
        provider_status="active",
        base_url=official_endpoint.base_url,
        api_key_ciphertext=encrypted_key,
        model_id="claude-sonnet-4-6",
        protocol_key="anthropic_messages",
        catalog_version="v1",
        capability={"supports_tool_call": True, "supports_reasoning": True},
        advanced_config={},
        budget=derive_model_run_budget(200_000, provider_output_limit=16_000),
        reasoning=ReasoningPolicy(mode="auto"),
        endpoint_mode="follow_default",
        endpoint_origin=official_endpoint.endpoint_origin,
        is_official_direct=True,
        catalog_endpoint_source=official_endpoint.endpoint_source,
    )

    hybrid_endpoint = resolve_effective_endpoint(
        provider_key="ofox",
        protocol_key="anthropic_messages",
        endpoint_mode="follow_default",
        fixed_base_url=None,
        provider_catalog_api_url="https://ofox.example/v1",
        model_catalog_api_url="https://ofox.example/zen/v1",
    )
    assert hybrid_endpoint.base_url == "https://ofox.example/zen"

    requests_seen: list[dict] = []
    call_counter = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal call_counter
        call_counter += 1
        body = json.loads(request.content.decode("utf-8"))
        requests_seen.append({"url": str(request.url), "body": body, "headers": dict(request.headers)})

        if "ofox.example" in str(request.url):
            return httpx2.Response(
                200,
                json={
                    "id": "msg_hybrid_1",
                    "type": "message",
                    "role": "assistant",
                    "model": body["model"],
                    "content": [{"type": "text", "text": "网关响应完成"}],
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 30, "output_tokens": 8},
                },
            )

        if call_counter == 1:
            return httpx2.Response(
                200,
                json={
                    "id": "msg_1",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-sonnet-4-6",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "lookup_page",
                            "input": {"page_id": 7},
                        }
                    ],
                    "stop_reason": "tool_use",
                    "stop_sequence": None,
                    "usage": {
                        "input_tokens": 120,
                        "output_tokens": 25,
                        "cache_creation_input_tokens": 60,
                        "cache_read_input_tokens": 40,
                    },
                },
            )

        return httpx2.Response(
            200,
            json={
                "id": "msg_2",
                "type": "message",
                "role": "assistant",
                "model": "claude-sonnet-4-5",
                "content": [{"type": "text", "text": "已完成第 7 页检查"}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {
                    "input_tokens": 150,
                    "output_tokens": 20,
                    "cache_creation_input_tokens": 0,
                    "cache_read_input_tokens": 90,
                },
            },
        )

    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(handler),
        timeout=httpx2.Timeout(600, connect=5),
    ) as http_client:
        official_model = AnthropicModel(
            official_config.model_id,
            provider=AnthropicProvider(
                api_key="sk-ant-mock-secret",
                base_url=official_config.base_url,
                http_client=http_client,
            ),
        )
        tool_invocations: list[int] = []

        def lookup_page(page_id: int) -> str:
            """测试用工具：读取页码详情。"""
            tool_invocations.append(page_id)
            return json.dumps({"page_id": page_id, "title": "封面"})

        agent = Agent(official_model, tools=[lookup_page])
        result = await agent.run(
            "检查第 7 页",
            model_settings=resolver.resolve_model_settings(official_config, purpose="chat"),
        )
        assert result.output == "已完成第 7 页检查"
        assert tool_invocations == [7]

        # 确认官方直连命中 /v1/messages（无双 /v1/v1），且默认注入顶层缓存控制 cache_control。
        assert len(requests_seen) == 2
        assert requests_seen[0]["url"] == "https://api.anthropic.com/v1/messages"
        assert isinstance(requests_seen[0]["body"].get("cache_control"), dict)

        usage = result.response.usage
        snapshot = usage_snapshot_from_value(usage)
        assert snapshot.cache_read_tokens == 90
        assert snapshot.input_tokens == usage.input_tokens
        assert snapshot.output_tokens == usage.output_tokens
        assert snapshot.context_used_tokens == snapshot.input_tokens + snapshot.output_tokens

        # 混合网关请求命中 /zen/v1/messages（无双 /v1/v1），模型 ID 原值透传且不启用默认 cache。
        hybrid_model = AnthropicModel(
            "anthropic/claude-opus-4.8",
            provider=AnthropicProvider(
                api_key="sk-ofox-secret",
                base_url=hybrid_endpoint.base_url,
                http_client=http_client,
            ),
        )
        gateway_config = ResolvedChatModel(
            id=11,
            scope="personal",
            name="Ofox Claude",
            status="active",
            provider_config_id=11,
            provider_config_name="Ofox",
            provider_key="ofox",
            provider_name="Ofox",
            provider_status="active",
            base_url=hybrid_endpoint.base_url,
            api_key_ciphertext=encrypted_key,
            model_id="anthropic/claude-opus-4.8",
            protocol_key="anthropic_messages",
            catalog_version="v1",
            capability={"supports_tool_call": True},
            advanced_config={},
            budget=derive_model_run_budget(200_000, provider_output_limit=16_000),
            reasoning=ReasoningPolicy(mode="auto"),
            endpoint_mode="follow_default",
            endpoint_origin=hybrid_endpoint.endpoint_origin,
            is_official_direct=False,
            catalog_endpoint_source="model_catalog",
        )
        hybrid_agent = Agent(hybrid_model)
        hybrid_result = await hybrid_agent.run(
            "你好",
            model_settings=resolver.resolve_model_settings(gateway_config, purpose="chat"),
        )
        assert hybrid_result.output == "网关响应完成"
        assert requests_seen[-1]["url"] == "https://ofox.example/zen/v1/messages"
        assert requests_seen[-1]["body"]["model"] == "anthropic/claude-opus-4.8"
        assert "cache_control" not in json.dumps(requests_seen[-1]["body"])


@pytest.mark.asyncio
async def test_anthropic_trace_client_redacts_x_api_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """开启 LLM HTTP Trace 时，Anthropic x-api-key 请求头中的明文密钥必须被脱敏。"""

    monkeypatch.setenv("AI_LLM_HTTP_TRACE_ENABLED", "true")
    monkeypatch.setenv("AI_LLM_HTTP_TRACE_DIR", str(tmp_path))
    get_settings.cache_clear()
    try:
        secret = "sk-ant-trace-secret-should-not-leak"
        config = ResolvedChatModel(
            id=99,
            scope="personal",
            name="Claude Trace",
            status="active",
            provider_config_id=99,
            provider_config_name="Anthropic",
            provider_key="anthropic",
            provider_name="Anthropic",
            provider_status="active",
            base_url="https://api.anthropic.com",
            api_key_ciphertext=LlmSecretCipher().encrypt(secret),
            model_id="claude-sonnet-4-6",
            protocol_key="anthropic_messages",
            catalog_version="v1",
            capability={},
            advanced_config={},
            budget=derive_model_run_budget(200_000),
            reasoning=ReasoningPolicy(mode="auto"),
        )
        client = build_llm_http_trace_client(config)
        assert isinstance(client, httpx2.AsyncClient)

        transport = httpx2.MockTransport(lambda req: httpx2.Response(200, json={"ok": True}))
        traced_client = httpx2.AsyncClient(
            transport=transport,
            event_hooks=client.event_hooks,
            timeout=httpx2.Timeout(600, connect=5),
        )
        async with traced_client:
            resp = await traced_client.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": secret},
                json={"model": "claude-sonnet-4-5"},
            )
            assert resp.status_code == 200
        await client.aclose()

        log_files = list(tmp_path.rglob("*.jsonl"))
        assert log_files
        content = "\n".join(file.read_text(encoding="utf-8") for file in log_files)
        assert secret not in content
        assert "[redacted]" in content
    finally:
        get_settings.cache_clear()
