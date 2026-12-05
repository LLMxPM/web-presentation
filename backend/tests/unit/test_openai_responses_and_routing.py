"""文件功能：验证端点路由、目录后缀映射、模板/漂移拒绝及原生 OpenAI Responses 本地历史与工具调用。"""

from __future__ import annotations

import json

import httpx2
import pytest
from pydantic_ai import Agent, DeferredToolRequests, DeferredToolResults, ToolCallPart
from pydantic_ai.messages import ModelMessagesTypeAdapter
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIResponsesModel
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider

from app.ai.chat_model_types import ResolvedChatModel
from app.ai.model_budget import derive_model_run_budget
from app.ai.model_protocols import (
    adapt_catalog_base_url,
    resolve_effective_endpoint,
)
from app.ai.pydantic_model_resolver import PydanticLlmModelResolver
from app.ai.secret_cipher import LlmSecretCipher
from app.core.exceptions import AppException
from app.schemas.model_config import ReasoningPolicy


def test_endpoint_resolution_suffix_mapping_template_guard_and_origin_drift() -> None:
    """核对固定地址原样透传、模型级 provider.api 优先、Google 单一 /v1beta 映射、模板拒绝与源站漂移保护。"""

    # 1. 固定地址原样透传，不做任何后缀剥离。
    fixed = resolve_effective_endpoint(
        provider_key="google",
        protocol_key="google_chat",
        endpoint_mode="fixed",
        fixed_base_url="https://custom.proxy.test/custom-path/v1beta",
        provider_catalog_api_url="https://generativelanguage.googleapis.com/v1beta",
        model_catalog_api_url="https://opencode.ai/zen/v1beta",
    )
    assert fixed.base_url == "https://custom.proxy.test/custom-path/v1beta"
    assert fixed.endpoint_origin == "https://custom.proxy.test"
    assert fixed.is_official_direct is False

    # 2. 跟随默认下模型级 provider.api 优先，且混合网关 Google 只剥离单个 /v1beta。
    hybrid_google = resolve_effective_endpoint(
        provider_key="opencode",
        protocol_key="google_chat",
        endpoint_mode="follow_default",
        fixed_base_url=None,
        provider_catalog_api_url="https://opencode.ai/zen/v1",
        model_catalog_api_url="https://opencode.ai/zen/v1beta",
        has_api_key=True,
        credential_origin="https://opencode.ai",
    )
    assert hybrid_google.base_url == "https://opencode.ai/zen"
    assert hybrid_google.endpoint_source == "model_catalog"
    assert hybrid_google.is_official_direct is False
    # 配合原生 GoogleProvider 构造客户端，验证最终路径无双 /v1beta/v1beta。
    client = httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda req: httpx2.Response(200, json={})),
        timeout=httpx2.Timeout(600, connect=5),
    )
    gp = GoogleProvider(api_key="sk-hybrid", base_url=hybrid_google.base_url, http_client=client)
    assert gp.base_url == "https://opencode.ai/zen"
    assert adapt_catalog_base_url("https://example.com/v1beta/v1beta", "google_chat") == "https://example.com/v1beta"

    # 3. 模板 URL 在请求前被拒绝。
    for bad_url in (
        "https://{resource}.openai.azure.com/openai/v1",
        "https://bedrock-runtime.${AWS_REGION}.amazonaws.com",
        "https://<gateway-host>/v1",
    ):
        with pytest.raises(AppException) as tmpl_err:
            resolve_effective_endpoint(
                provider_key="openai",
                protocol_key="openai_compatible_chat",
                endpoint_mode="follow_default",
                fixed_base_url=None,
                provider_catalog_api_url=bad_url,
            )
        assert tmpl_err.value.code == "AI_LLM_BASE_URL_TEMPLATE_UNRESOLVED"

    # 4. 持有密钥且目录将默认源站迁至新域名时触发源站漂移保护。
    with pytest.raises(AppException) as drift_err:
        resolve_effective_endpoint(
            provider_key="opencode",
            protocol_key="openai_responses",
            endpoint_mode="follow_default",
            fixed_base_url=None,
            provider_catalog_api_url="https://new-domain.example/v1",
            has_api_key=True,
            credential_origin="https://opencode.ai",
        )
    assert drift_err.value.code == "AI_LLM_CREDENTIAL_ORIGIN_DRIFT"


@pytest.mark.asyncio
async def test_openai_responses_mock_http_store_false_tools_pause_resume_and_cross_model_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OpenAI Responses 走 httpx2 传输且 store=false；官方开缓存而网关不开；本地历史可工具调用、暂停恢复及跨模型续跑。"""

    monkeypatch.setattr("pydantic_ai.models.ALLOW_MODEL_REQUESTS", True)
    encrypted_key = LlmSecretCipher().encrypt("sk-responses-test")
    resolver = PydanticLlmModelResolver()

    official_config = ResolvedChatModel(
        id=1,
        scope="personal",
        name="GPT-5",
        status="active",
        provider_config_id=10,
        provider_config_name="OpenAI 官方",
        provider_key="openai",
        provider_name="OpenAI",
        provider_status="active",
        base_url="https://api.openai.com/v1",
        api_key_ciphertext=encrypted_key,
        model_id="gpt-5",
        protocol_key="openai_responses",
        catalog_version="v1",
        capability={"supports_tool_call": True, "supports_reasoning": True, "reasoning_options": {"types": ["effort"], "effort": ["low", "high"]}},
        advanced_config={},
        budget=derive_model_run_budget(200_000, provider_output_limit=16_000),
        reasoning=ReasoningPolicy(mode="effort", value="high"),
        endpoint_mode="follow_default",
        endpoint_origin="https://api.openai.com",
        is_official_direct=True,
    )
    gateway_config = ResolvedChatModel(
        id=2,
        scope="personal",
        name="Gateway GPT-5",
        status="active",
        provider_config_id=11,
        provider_config_name="OpenCode",
        provider_key="opencode",
        provider_name="OpenCode",
        provider_status="active",
        base_url="https://opencode.ai/zen/v1",
        api_key_ciphertext=encrypted_key,
        model_id="gpt-5",
        protocol_key="openai_responses",
        catalog_version="v1",
        capability={"supports_tool_call": True, "supports_reasoning": True, "reasoning_options": {"types": ["effort"], "effort": ["low", "high"]}},
        advanced_config={},
        budget=derive_model_run_budget(200_000, provider_output_limit=16_000),
        reasoning=ReasoningPolicy(mode="effort", value="high"),
        endpoint_mode="follow_default",
        endpoint_origin="https://opencode.ai",
        is_official_direct=False,
    )

    assert resolver.resolve_model_settings(official_config, purpose="chat") == {
        "max_tokens": 16_000,
        "openai_store": False,
        "thinking": "high",
        "cache": True,
    }
    assert resolver.resolve_model_settings(gateway_config, purpose="chat") == {
        "max_tokens": 16_000,
        "openai_store": False,
        "thinking": "high",
    }

    requests_seen: list[dict] = []
    turn_counter = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal turn_counter
        turn_counter += 1
        body = json.loads(request.content.decode("utf-8"))
        requests_seen.append({"url": str(request.url), "body": body})

        if str(request.url).endswith("/chat/completions"):
            return httpx2.Response(
                200,
                json={
                    "id": f"chatcmpl-{turn_counter}",
                    "object": "chat.completion",
                    "created": 1700000000,
                    "model": "qwen-plus",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "跨模型接续完成"},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50},
                },
            )

        assert body.get("store") is False
        assert "previous_response_id" not in body

        if turn_counter == 1:
            output_items = [
                {
                    "id": "rs_1",
                    "type": "reasoning",
                    "summary": [{"type": "summary_text", "text": "先确认页码再修改"}],
                    "encrypted_content": "enc_reasoning_payload_abc",
                },
                {
                    "id": "fc_1",
                    "type": "function_call",
                    "call_id": "call_read_1",
                    "name": "ask_user",
                    "arguments": json.dumps({"question": "确认修改第几页？"}),
                },
            ]
        else:
            output_items = [
                {
                    "id": "msg_1",
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "output_text", "text": "已按确认范围更新", "annotations": []}],
                }
            ]
        return httpx2.Response(
            200,
            json={
                "id": f"resp_{turn_counter}",
                "object": "response",
                "created_at": 1700000000,
                "status": "completed",
                "model": "gpt-5",
                "output": output_items,
                "usage": {
                    "input_tokens": 50,
                    "output_tokens": 15,
                    "total_tokens": 65,
                    "input_tokens_details": {"cached_tokens": 20},
                    "output_tokens_details": {"reasoning_tokens": 5},
                },
            },
        )

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http_client:
        responses_model = OpenAIResponsesModel(
            "gpt-5",
            provider=OpenAICompatibleProvider(
                name="opencode",
                base_url="https://opencode.ai/zen/v1",
                api_key="sk-responses-test",
                http_client=http_client,
            ),
        )
        chat_model = OpenAIChatModel(
            "qwen-plus",
            provider=OpenAICompatibleProvider(
                name="alibaba-cn",
                base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
                api_key="sk-chat-test",
                http_client=http_client,
            ),
        )

        def ask_user(question: str) -> str:  # noqa: ARG001
            """占位工具定义。"""
            raise AssertionError("deferred tool should pause before execution")

        agent_responses = Agent(responses_model, output_type=[str, DeferredToolRequests])
        agent_responses.tool_plain(ask_user, requires_approval=True)

        settings = resolver.resolve_model_settings(gateway_config, purpose="chat")
        first = await agent_responses.run("修改页面", model_settings=settings)
        assert isinstance(first.output, DeferredToolRequests)
        serialized_history = ModelMessagesTypeAdapter.dump_python(first.all_messages(), mode="json")
        restored_history = ModelMessagesTypeAdapter.validate_python(serialized_history)

        resumed = await agent_responses.run(
            None,
            message_history=restored_history,
            deferred_tool_results=DeferredToolResults(calls={"call_read_1": "第 1 页"}),
            model_settings=settings,
        )
        assert resumed.output == "已按确认范围更新"

        # 第二次 Responses 请求应回传序列化/恢复后的加密思考项（encrypted_content）。
        second_input_json = json.dumps(requests_seen[1]["body"].get("input"))
        assert "enc_reasoning_payload_abc" in second_input_json

        # 将含密文思考块与工具配对的历史切到另一台原生 Chat 模型，应正常续跑。
        full_serialized = ModelMessagesTypeAdapter.dump_python(resumed.all_messages(), mode="json")
        agent_chat = Agent(chat_model, tools=[])
        third = await agent_chat.run(
            "请总结修改结果",
            message_history=ModelMessagesTypeAdapter.validate_python(full_serialized),
        )
        assert third.output == "跨模型接续完成"
        assert requests_seen[0]["url"] == "https://opencode.ai/zen/v1/responses"
        assert requests_seen[2]["url"] == "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"

    # 确保未传入 trace 时 resolver 正常构造 OpenAIProvider。
    direct_model = resolver.resolve_model(official_config)
    assert isinstance(direct_model, OpenAIResponsesModel)
    assert isinstance(direct_model.provider, OpenAIProvider)
