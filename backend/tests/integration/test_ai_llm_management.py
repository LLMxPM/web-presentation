"""文件功能：验证拆分后的 Chat/Image 模型配置、目录、Key 复用与槽位绑定集成契约。"""

from __future__ import annotations

from httpx import AsyncClient


async def _chat_provider(
    client: AsyncClient,
    *,
    catalog_provider_key: str = "openai",
    scope: str = "personal",
    api_key: str | None = "sk-chat-test",
    copy_api_key_from: dict | None = None,
    name: str = "OpenAI 连接",
) -> dict:
    """创建目录聊天供应商连接。"""

    payload: dict = {
        "name": name,
        "scope": scope,
        "catalog_provider_key": catalog_provider_key,
        "base_url": "https://api.openai.com/v1" if catalog_provider_key == "openai" else None,
    }
    if copy_api_key_from is not None:
        payload["copy_api_key_from"] = copy_api_key_from
    elif api_key is not None:
        payload["api_key"] = api_key
    response = await client.post("/api/ai/chat-provider-configs", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def _chat_model(client: AsyncClient, provider_id: int, *, tool_call: bool = True, scope: str = "personal") -> dict:
    """创建显式声明能力的聊天模型。"""

    response = await client.post(
        "/api/ai/chat-model-configs",
        json={
            "name": "内容模型",
            "scope": scope,
            "provider_config_id": provider_id,
            "model_id": "manual-chat-model",
            "capability_override": {
                "context_tokens": 200_000,
                "input_tokens": 191_808,
                "output_tokens": 8_192,
                "supports_tool_call": tool_call,
                "supports_reasoning": True,
            },
            "advanced_config": {"temperature": 0.2},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _image_model(client: AsyncClient, *, scope: str = "personal") -> dict:
    """创建独立的图片供应商和模型。"""

    provider = await client.post(
        "/api/ai/image-provider-configs",
        json={
            "name": "OpenAI 图片连接",
            "scope": scope,
            "provider_key": "openai_image",
            "base_url": "https://api.openai.com/v1",
            "api_key": "sk-image-test",
        },
    )
    assert provider.status_code == 201, provider.text
    model = await client.post(
        "/api/ai/image-model-configs",
        json={
            "name": "图片模型",
            "scope": scope,
            "provider_config_id": provider.json()["id"],
            "model_id": "gpt-image-2",
            "advanced_config": {},
        },
    )
    assert model.status_code == 201, model.text
    return model.json()


async def test_catalog_and_provider_protocol_are_server_controlled(authenticated_client: AsyncClient) -> None:
    """目录只展示已实现协议，跟随模式不把目录默认 URL 写入连接 base_url。"""

    catalog = await authenticated_client.get("/api/ai/chat-provider-catalog")
    assert catalog.status_code == 200
    assert all(item["protocol_key"] not in {"bedrock", "bedrock_converse"} for item in catalog.json())
    assert any(item["provider_key"] == "openai" and item["protocol_key"] == "openai_responses" for item in catalog.json())
    assert any(item["provider_key"] == "anthropic" and item["protocol_key"] == "anthropic_messages" for item in catalog.json())

    provider = await _chat_provider(authenticated_client)
    assert provider["protocol_key"] == "openai_responses"
    assert provider["endpoint_mode"] == "fixed"
    assert provider["has_api_key"] is True
    assert "catalog_provider_key" not in provider
    assert "sk-chat-test" not in str(provider)

    follow_provider_res = await authenticated_client.post(
        "/api/ai/chat-provider-configs",
        json={
            "name": "跟随默认 OpenAI",
            "catalog_provider_key": "openai",
            "endpoint_mode": "follow_default",
            "api_key": "sk-follow-secret",
        },
    )
    assert follow_provider_res.status_code == 201, follow_provider_res.text
    follow_provider = follow_provider_res.json()
    assert follow_provider["endpoint_mode"] == "follow_default"
    assert follow_provider["base_url"] is None
    assert follow_provider["default_base_url"] == "https://api.openai.com/v1"

    template_rejected = await authenticated_client.post(
        "/api/ai/chat-provider-configs",
        json={
            "name": "模板拒绝",
            "catalog_provider_key": "openai",
            "endpoint_mode": "fixed",
            "base_url": "https://{resource}.openai.azure.com/v1",
            "api_key": "sk-template",
        },
    )
    assert template_rejected.status_code == 400
    assert template_rejected.json()["code"] == "AI_LLM_BASE_URL_TEMPLATE_UNRESOLVED"

    model = await _chat_model(authenticated_client, provider["id"])
    assert model["effective_budget"]["input_tokens"] == 191_808
    assert model["effective_budget"]["request_output_tokens"] == 8_192
    assert model["reasoning_choices"]["supported"] is True


async def test_custom_openai_compatible_is_rejected(authenticated_client: AsyncClient) -> None:
    """已彻底移除自定义 OpenAI-compatible 供应商入口，必须关联目录供应商。"""

    rejected = await authenticated_client.post(
        "/api/ai/chat-provider-configs",
        json={"name": "自定义", "catalog_provider_key": "", "base_url": "https://compatible.example/v1", "api_key": "sk-test"},
    )
    assert rejected.status_code == 422

    unknown = await authenticated_client.post(
        "/api/ai/chat-provider-configs",
        json={"name": "未收录", "catalog_provider_key": "custom-openai-compatible", "base_url": "https://compatible.example/v1"},
    )
    assert unknown.status_code == 400
    assert unknown.json()["code"] == "AI_CHAT_PROVIDER_CATALOG_UNKNOWN"


async def test_api_key_copy_across_domains_and_scope_isolation(authenticated_client: AsyncClient) -> None:
    """同范围允许在聊天/生图间复用 API Key，普通用户禁止跨 scope 复制全局 Key。"""

    chat_provider = await _chat_provider(authenticated_client, scope="personal", api_key="sk-shared-secret")
    copied_image = await authenticated_client.post(
        "/api/ai/image-provider-configs",
        json={
            "name": "复用聊天密钥的生图连接",
            "scope": "personal",
            "provider_key": "openai_image",
            "copy_api_key_from": {"domain": "chat", "provider_config_id": chat_provider["id"]},
        },
    )
    assert copied_image.status_code == 201, copied_image.text
    assert copied_image.json()["has_api_key"] is True
    assert copied_image.json()["api_key_masked"] == chat_provider["api_key_masked"]

    global_chat = await _chat_provider(
        authenticated_client,
        scope="global",
        api_key="sk-global-secret-key",
        name="全局连接",
    )

    cross_scope_admin = await authenticated_client.post(
        "/api/ai/image-provider-configs",
        json={
            "name": "跨范围复制",
            "scope": "personal",
            "provider_key": "openai_image",
            "copy_api_key_from": {"domain": "chat", "provider_config_id": global_chat["id"]},
        },
    )
    assert cross_scope_admin.status_code == 403
    assert cross_scope_admin.json()["code"] == "AI_API_KEY_COPY_SCOPE_FORBIDDEN"

    # 普通用户同样不能复制全局 Key，也不能与手填 api_key 混用
    created_user = await authenticated_client.post(
        "/api/users",
        json={"username": "copyuser", "display_name": "普通用户", "password": "User123456", "role": "workspace_user"},
    )
    assert created_user.status_code == 201
    await authenticated_client.post("/api/auth/logout")
    login = await authenticated_client.post("/api/auth/login", json={"username": "copyuser", "password": "User123456"})
    assert login.status_code == 200

    stolen_attempt = await authenticated_client.post(
        "/api/ai/chat-provider-configs",
        json={
            "name": "尝试偷全局Key",
            "scope": "personal",
            "catalog_provider_key": "openai",
            "base_url": "https://attacker.example/v1",
            "copy_api_key_from": {"domain": "chat", "provider_config_id": global_chat["id"]},
        },
    )
    assert stolen_attempt.status_code == 403
    assert stolen_attempt.json()["code"] == "AI_API_KEY_COPY_SCOPE_FORBIDDEN"

    both_rejected = await authenticated_client.post(
        "/api/ai/chat-provider-configs",
        json={
            "name": "互斥校验",
            "scope": "personal",
            "catalog_provider_key": "openai",
            "api_key": "sk-direct",
            "copy_api_key_from": {"domain": "chat", "provider_config_id": global_chat["id"]},
        },
    )
    assert both_rejected.status_code == 422


async def test_capability_override_cannot_spoof_catalog_metadata(authenticated_client: AsyncClient) -> None:
    """用户只能覆盖客观能力字段，不能伪造目录来源和验证状态。"""

    provider = await _chat_provider(authenticated_client)
    rejected = await authenticated_client.post(
        "/api/ai/chat-model-configs",
        json={
            "name": "伪造目录模型",
            "provider_config_id": provider["id"],
            "model_id": "manual-model",
            "capability_override": {"source": "models.dev", "verified": True},
        },
    )
    assert rejected.status_code == 400
    assert rejected.json()["code"] == "AI_CHAT_CAPABILITY_OVERRIDE_INVALID"


async def test_chat_binding_only_validates_slot_capability(authenticated_client: AsyncClient) -> None:
    """槽位只绑定模型并校验客观能力，不再接收推理或 token 预算。"""

    provider = await _chat_provider(authenticated_client)
    unsupported = await _chat_model(authenticated_client, provider["id"], tool_call=False)
    rejected = await authenticated_client.put(
        "/api/ai/chat-model-bindings/agent_coordinator",
        json={"model_config_id": unsupported["id"]},
    )
    assert rejected.status_code == 409

    supported = await _chat_model(authenticated_client, provider["id"])
    bound = await authenticated_client.put(
        "/api/ai/chat-model-bindings/agent_coordinator",
        json={"model_config_id": supported["id"]},
    )
    assert bound.status_code == 200
    assert bound.json()["slot_label"] == "内容助手"
    assert bound.json()["provider_config_id"] == provider["id"]
    assert bound.json()["provider_name"] == "OpenAI"
    assert bound.json()["model_id"] == "manual-chat-model"

    rejected_policy = await authenticated_client.put(
        "/api/ai/chat-model-bindings/agent_coordinator",
        json={
            "model_config_id": supported["id"],
            "policy": {"reasoning": {"mode": "auto"}, "input_budget_tokens": 195_000, "output_budget_tokens": 8_192},
        },
    )
    assert rejected_policy.status_code == 422


async def test_image_binding_scope_isolation_and_admin_guard(authenticated_client: AsyncClient) -> None:
    """生图槽位显式 scope=global 仅管理员可读且不混入个人绑定。"""

    global_img = await _image_model(authenticated_client, scope="global")
    bound_global = await authenticated_client.put(
        "/api/ai/image-model-bindings/image_generation",
        json={"scope": "global", "model_config_id": global_img["id"]},
    )
    assert bound_global.status_code == 200
    res_global = await authenticated_client.get("/api/ai/image-model-bindings/image_generation", params={"scope": "global"})
    assert res_global.status_code == 200
    assert res_global.json()["model_config_id"] == global_img["id"]
    assert res_global.json()["inherited_from_global"] is False

    res_personal = await authenticated_client.get("/api/ai/image-model-bindings/image_generation", params={"scope": "personal"})
    assert res_personal.status_code == 200
    assert res_personal.json()["model_config_id"] is None

    created_user = await authenticated_client.post(
        "/api/users",
        json={"username": "imgreader", "display_name": "普通用户", "password": "User123456", "role": "workspace_user"},
    )
    assert created_user.status_code == 201
    await authenticated_client.post("/api/auth/logout")
    await authenticated_client.post("/api/auth/login", json={"username": "imgreader", "password": "User123456"})

    forbidden = await authenticated_client.get("/api/ai/image-model-bindings/image_generation", params={"scope": "global"})
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "AI_IMAGE_GLOBAL_ADMIN_REQUIRED"


async def test_chat_and_image_domains_cannot_cross_bind(authenticated_client: AsyncClient) -> None:
    """两类模型使用独立 ID 域、接口和槽位，交叉绑定会被拒绝。"""

    provider = await _chat_provider(authenticated_client)
    chat = await _chat_model(authenticated_client, provider["id"])
    image = await _image_model(authenticated_client)

    wrong_image = await authenticated_client.put(
        "/api/ai/image-model-bindings/image_generation",
        json={"model_config_id": chat["id"] + 100_000},
    )
    wrong_chat = await authenticated_client.put(
        "/api/ai/chat-model-bindings/agent_coordinator",
        json={"model_config_id": image["id"] + 100_000},
    )
    assert wrong_image.status_code == 404
    assert wrong_chat.status_code == 404


async def test_removed_mixed_endpoints_return_not_found(authenticated_client: AsyncClient) -> None:
    """旧混合接口一次性移除，不形成隐式兼容层。"""

    for path in ("/api/ai/llm-providers", "/api/ai/llm-provider-configs", "/api/ai/llm-configs", "/api/ai/llm-slots"):
        response = await authenticated_client.get(path)
        assert response.status_code == 404


async def test_delete_chat_model_blocked_when_active_run_exists(authenticated_client: AsyncClient) -> None:
    """存在活跃 Run 时禁止删除关联聊天模型。"""

    from sqlalchemy import select
    from app.db.session import get_session_factory
    from app.models.ai_agent_runtime import AiAgentRun, AiAgentSession
    from app.models.user import User

    provider = await _chat_provider(authenticated_client)
    chat = await _chat_model(authenticated_client, provider["id"])
    ws_res = await authenticated_client.post("/api/workspaces", json={"name": "聊天模型保护空间", "status": "active"})
    assert ws_res.status_code == 200
    workspace_id = int(ws_res.json()["id"])

    async with get_session_factory()() as session:
        user = await session.scalar(select(User).where(User.username == "admin"))
        assert user is not None
        agent_session = AiAgentSession(
            session_id="session-test-chat-del",
            agent_id="agent-coordinator",
            user_id=user.id,
            workspace_id=workspace_id,
            session_name="测试会话",
        )
        session.add(agent_session)
        await session.flush()
        session.add(
            AiAgentRun(
                run_id="run-test-chat-del",
                session_id=agent_session.session_id,
                agent_id="agent-coordinator",
                user_id=user.id,
                workspace_id=workspace_id,
                scope_type="workspace",
                source="test",
                status="paused",
                llm_config_id=chat["id"],
            )
        )
        await session.commit()

    blocked = await authenticated_client.delete(f"/api/ai/chat-model-configs/{chat['id']}")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "AI_CHAT_MODEL_ACTIVE_RUN_IN_USE"


async def test_delete_image_model_with_existing_jobs_and_binding(authenticated_client: AsyncClient) -> None:
    """图片模型绑定到槽位且包含历史任务记录时，删除模型会清理绑定与任务。"""

    from sqlalchemy import select
    from app.db.session import get_session_factory
    from app.models.ai_agent_runtime import AiAgentRun, AiAgentSession
    from app.models.ai_image_generation import AiImageGenerationJob
    from app.models.ai_image_model import AiImageModelConfig, AiImageSlotBinding
    from app.models.user import User

    image = await _image_model(authenticated_client)
    model_id = image["id"]

    bound = await authenticated_client.put(
        "/api/ai/image-model-bindings/image_generation",
        json={"model_config_id": model_id},
    )
    assert bound.status_code == 200

    ws_res = await authenticated_client.post("/api/workspaces", json={"name": "图片任务测试工作空间", "status": "active"})
    assert ws_res.status_code == 200
    workspace_id = int(ws_res.json()["id"])

    async with get_session_factory()() as session:
        user = await session.scalar(select(User).where(User.username == "admin"))
        assert user is not None

        agent_session = AiAgentSession(
            session_id="session-test-img-del",
            agent_id="agent-coordinator",
            user_id=user.id,
            workspace_id=workspace_id,
            session_name="测试会话",
        )
        session.add(agent_session)
        await session.flush()

        run = AiAgentRun(
            run_id="run-test-img-del",
            session_id=agent_session.session_id,
            agent_id="agent-coordinator",
            user_id=user.id,
            workspace_id=workspace_id,
            scope_type="workspace",
            source="test",
            status="completed",
        )
        session.add(run)
        await session.flush()

        job = AiImageGenerationJob(
            job_id="job-test-img-del",
            run_id=run.run_id,
            session_id=agent_session.session_id,
            tool_call_id="call-img-del",
            deferred_tool_call_id="call-img-del",
            user_id=user.id,
            workspace_id=workspace_id,
            model_config_id=model_id,
            operation="generate_image",
            status="completed",
            request_json={"prompt": "test"},
            model_snapshot_json={},
        )
        session.add(job)
        await session.commit()

    del_res = await authenticated_client.delete(f"/api/ai/image-model-configs/{model_id}")
    assert del_res.status_code == 200, del_res.text

    async with get_session_factory()() as session:
        assert await session.get(AiImageModelConfig, model_id) is None
        assert (
            await session.scalar(
                select(AiImageGenerationJob.id).where(AiImageGenerationJob.model_config_id == model_id)
            )
            is None
        )
        binding = await session.scalar(
            select(AiImageSlotBinding).where(AiImageSlotBinding.model_config_id == model_id)
        )
        assert binding is None
