"""文件功能：验证 Models.dev 协议白名单、目录同步和保守能力策略。"""

from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models.ai_model_catalog import AiChatModelCatalog
from app.services.ai_model_catalog_service import AiModelCatalogService, resolve_catalog_protocol
from app.ai.model_protocols import resolve_model_catalog_protocol


def test_protocol_mapping_should_reject_unimplemented_sdks() -> None:
    """目录只映射到平台当前已接入的协议，开放 Anthropic 并继续拒绝 Bedrock。"""

    assert resolve_catalog_protocol("openai", "@ai-sdk/openai") == "openai_responses"
    assert resolve_catalog_protocol("community", "@ai-sdk/openai-compatible") == "openai_compatible_chat"
    assert resolve_catalog_protocol("anthropic", "@ai-sdk/anthropic") == "anthropic_messages"
    assert resolve_catalog_protocol("bedrock", "@ai-sdk/amazon-bedrock") is None


def test_model_protocol_should_honor_models_dev_model_override() -> None:
    """混合供应商的模型级 SDK 覆盖应优先于供应商默认协议，未知 SDK 仍不可选。"""

    assert resolve_model_catalog_protocol(
        "opencode-go",
        "@ai-sdk/openai-compatible",
        "@ai-sdk/openai",
    ) == "openai_responses"
    assert resolve_model_catalog_protocol(
        "opencode-go",
        "@ai-sdk/openai-compatible",
        "@ai-sdk/anthropic",
    ) == "anthropic_messages"
    assert resolve_model_catalog_protocol(
        "opencode",
        "@ai-sdk/openai-compatible",
        "@ai-sdk/google",
    ) == "google_chat"
    assert resolve_model_catalog_protocol("openai", "@ai-sdk/openai", "@ai-sdk/openai") == "openai_responses"
    assert resolve_model_catalog_protocol("openai", "@ai-sdk/openai", "@ai-sdk/amazon-bedrock") is None


@pytest.mark.asyncio
async def test_catalog_sync_should_keep_only_supported_providers(tmp_path) -> None:
    """同步后仅保存白名单供应商，并正确投影模型限制与能力。"""

    path = tmp_path / "catalog.db"
    sync_engine = create_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    engine = create_async_engine(f"sqlite+aiosqlite:///{path.as_posix()}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    payload = {
        "demo": {"id": "demo", "name": "Demo", "api": "https://demo.test/v1", "npm": "@ai-sdk/openai-compatible", "models": {
            "demo-chat": {"id": "demo-chat", "name": "Demo Chat", "limit": {"context": 100000, "input": 90000, "output": 10000},
                "modalities": {"input": ["text", "image"], "output": ["text"]}, "tool_call": True, "reasoning": True,
                "reasoning_options": [{"type": "toggle"}, {"type": "effort", "values": ["none", "low", "high"]}]},
            "demo-luna": {"id": "demo-luna", "name": "Demo Luna", "provider": {"npm": "@ai-sdk/openai"},
                "limit": {"context": 100000, "input": 90000, "output": 10000}, "tool_call": True},
            "demo-anthropic": {"id": "demo-anthropic", "name": "Demo Anthropic", "provider": {"npm": "@ai-sdk/anthropic"},
                "limit": {"context": 100000, "input": 90000, "output": 10000}, "tool_call": True},
            "demo-google": {"id": "demo-google", "name": "Demo Google", "provider": {"npm": "@ai-sdk/google"},
                "limit": {"context": 100000, "input": 90000, "output": 10000}, "tool_call": True}
        }},
        "anthropic": {"id": "anthropic", "name": "Anthropic", "npm": "@ai-sdk/anthropic", "models": {}},
        "amazon-bedrock": {"id": "amazon-bedrock", "name": "Amazon Bedrock", "npm": "@ai-sdk/amazon-bedrock", "models": {}},
    }
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=json.dumps(payload).encode(), headers={"etag": "v1"}))
    async with factory() as session, httpx.AsyncClient(transport=transport) as client:
        state = await AiModelCatalogService(session).sync(force=True, client=client)
        providers = await AiModelCatalogService(session).list_providers()
        model = await session.get(AiChatModelCatalog, 1)
        assert state.catalog_version
        assert [item.provider_key for item in providers] == ["anthropic", "demo"]
        assert model is not None
        assert model.input_tokens == 90000
        assert model.protocol_key == "openai_compatible_chat"
        assert model.supports_tool_call is True
        assert model.input_modalities_json == ["text", "image"]
        assert model.reasoning_options_json == {
            "types": ["toggle", "effort"],
            "effort": ["none", "low", "high"],
        }
        catalog_models = await AiModelCatalogService(session).list_models("demo", limit=20)
        assert {item.model_id for item in catalog_models} == {"demo-chat", "demo-luna", "demo-anthropic", "demo-google"}
        assert next(item for item in catalog_models if item.model_id == "demo-luna").protocol_key == "openai_responses"
        assert next(item for item in catalog_models if item.model_id == "demo-anthropic").protocol_key == "anthropic_messages"
        assert next(item for item in catalog_models if item.model_id == "demo-google").protocol_key == "google_chat"
    await engine.dispose()


@pytest.mark.asyncio
async def test_catalog_sync_should_bypass_304_and_interval_when_rule_version_changes(tmp_path) -> None:
    """rule_version 变化时应绕过周期缓存，不发 If-None-Match，完成全量重投影并刷新规则版本。"""

    from app.ai.model_protocols import CATALOG_RULE_FINGERPRINT
    from app.core.time_utils import utc_now
    from app.models.ai_model_catalog import AiModelCatalogSyncState

    path = tmp_path / "catalog-rule.db"
    sync_engine = create_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    engine = create_async_engine(f"sqlite+aiosqlite:///{path.as_posix()}")
    factory = async_sessionmaker(engine, expire_on_commit=False)

    payload = {
        "openai": {
            "id": "openai",
            "name": "OpenAI",
            "api": "https://api.openai.com/v1",
            "npm": "@ai-sdk/openai",
            "models": {
                "gpt-5": {
                    "id": "gpt-5",
                    "name": "GPT-5",
                    "limit": {"context": 200000, "input": 180000, "output": 20000},
                    "tool_call": True,
                }
            },
        }
    }
    captured_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.append(dict(request.headers))
        return httpx.Response(200, content=json.dumps(payload).encode(), headers={"etag": "v2"})

    async with factory() as session:
        session.add(
            AiModelCatalogSyncState(
                id=1,
                etag="old-etag",
                catalog_version="old-ver",
                rule_version="stale-rule-version",
                last_success_at=utc_now(),
            )
        )
        await session.commit()

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            state = await AiModelCatalogService(session).sync(force=False, client=client)

        assert len(captured_headers) == 1
        assert "if-none-match" not in {k.lower() for k in captured_headers[0]}
        assert state.etag == "v2"
        assert state.rule_version == CATALOG_RULE_FINGERPRINT
        models = await AiModelCatalogService(session).list_models("openai")
        assert [item.protocol_key for item in models] == ["openai_responses"]

        # 规则未变且在周期内时直接跳过请求。
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await AiModelCatalogService(session).sync(force=False, client=client)
        assert len(captured_headers) == 1
    await engine.dispose()
