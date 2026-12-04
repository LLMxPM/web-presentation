"""文件功能：提供 Editor 内容助手使用的 BFF 路由，负责会话管理、会话命名与 Pydantic AI 运行代理。"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, FastAPI, File, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.registry import AgentRegistry
from app.ai.background_run_manager import AgentBackgroundRunManager
from app.ai.runtime_context_builder import build_agent_runtime_context
from app.ai.session_facade_pydantic import AgentSessionFacade
from app.api.dependencies import get_current_user
from app.core.exceptions import AppException
from app.db.session import get_db_session, get_session_factory
from app.schemas.agent import (
    AgentActiveRunItem,
    AgentCancelRunRequest,
    AgentCancelRunResponse,
    AgentContinueRunRequest,
    AgentContextStatusItem,
    AgentDescriptor,
    AgentImageAttachmentItem,
    AgentImageAttachmentPromoteRequest,
    AgentMessageItem,
    AgentRunStartResponse,
    AgentScopeContext,
    AgentSessionItem,
    AgentSessionRuntimeSnapshot,
    AgentRunRequest,
    CreateAgentSessionRequest,
    RenameAgentSessionRequest,
    UpdateAgentSessionPreferencesRequest,
)
from app.schemas.common import MessageResponse
from app.schemas.agent_config import (
    AgentCodeStandardConfigItem,
    AgentCodeStandardUpdateRequest,
    AgentCatalogItem,
    AgentConfigItem,
    AgentConfigUpdateRequest,
    AgentToolConfigUpdateRequest,
    CodeStandardType,
)
from app.services.ai_agent_config_service import AiAgentConfigService
from app.services.ai_chat_runtime_service import AiChatRuntimeService
from app.services.ai_image_config_service import AiImageConfigService
from app.services.agent_image_attachment_service import AgentImageAttachmentService
from app.services.auth_service import AuthContext
from app.services.page_service import PageService
from app.services.project_service import ProjectService
from app.services.workspace_component_service import WorkspaceComponentService
from app.repositories.workspace_repository import WorkspaceRepository
from app.ai.agent import AGENT_COORDINATOR_AGENT_ID, AgentRuntimeContext
from app.ai.registry import RegisteredAgentDescriptor
from app.core.config import get_settings


def require_ai_enabled() -> None:
    """守卫依赖：平台管理员禁用 AI 运营功能时统一拦截，返回 403。"""
    if not get_settings().ai_enabled:
        raise AppException(
            status_code=403,
            code="AI_FEATURE_DISABLED",
            detail="平台管理员已禁用 AI 相关功能，请在系统设置中启用后再试。",
        )


router = APIRouter(prefix="/ai", dependencies=[Depends(require_ai_enabled)])


@router.get("/agents", response_model=list[AgentDescriptor])
async def list_agents(
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    project_id: int | None = None,
    page_id: int | None = None,
    component_id: int | None = None,
    scope_type: Literal["workspace", "project", "page", "component"] | None = None,
    source: str = "editor-page-detail",
    agent_id: str | None = None,
) -> list[AgentDescriptor]:
    """返回当前页面范围内可用的 Agent 列表。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        project_id=project_id,
        page_id=page_id,
        component_id=component_id,
        scope_type=scope_type,
        source=source,
    )
    registry = _get_agent_registry(request)
    slot_lookup = await AiChatRuntimeService(
        session,
        user_id=current.user.id,
        user_role=current.user.role,
    ).get_slot_binding_lookup()
    config_service = AiAgentConfigService(session, user_id=current.user.id)
    image_service = AiImageConfigService(
        session,
        user_id=current.user.id,
        user_role=current.user.role,
    )
    descriptors = registry.list_descriptors()
    if agent_id:
        descriptors = [registry.get_descriptor(agent_id)]
    result: list[AgentDescriptor] = []
    for descriptor in descriptors:
        agent_config = await config_service.get_config_summary(descriptor.id)
        binding = slot_lookup.get(descriptor.llm_slot) if descriptor.llm_slot else None
        image_analysis_binding = slot_lookup.get("image_understanding")
        image_generation_binding = await image_service.get_binding()
        required_llm_slots = _resolve_required_llm_slots(registry, descriptor)
        llm_binding_ready = bool(required_llm_slots) and all(
            bool((slot_lookup.get(slot) if slot else None) and slot_lookup[slot].binding_ready)
            for slot in required_llm_slots
        )
        result.append(
            AgentDescriptor(
                id=descriptor.id,
                name=descriptor.name,
                icon=descriptor.icon,
                summary=descriptor.summary,
                default_session_name=descriptor.default_session_name,
                capabilities=list(descriptor.capabilities),
                scope_type=descriptor.scope_type,
                entry_kind=descriptor.entry_kind,  # type: ignore[arg-type]
                available=_is_agent_available(descriptor, scope),
                unavailable_reason=_resolve_unavailable_reason(descriptor, scope),
                llm_slot=descriptor.llm_slot,
                llm_binding_ready=llm_binding_ready,
                bound_llm_name=binding.model_name if binding else None,
                bound_provider_label=binding.provider_name if binding else None,
                supports_image_input=binding.supports_image_input if binding else False,
                image_analysis_available=bool(
                    descriptor.id == AGENT_COORDINATOR_AGENT_ID
                    and image_analysis_binding
                    and image_analysis_binding.binding_ready
                ),
                image_analysis_unavailable_reason=(
                    None
                    if descriptor.id == AGENT_COORDINATOR_AGENT_ID
                    and image_analysis_binding
                    and image_analysis_binding.binding_ready
                    else "请前往 AI 设置配置图片理解模型。"
                ),
                image_generation_available=bool(
                    descriptor.id == AGENT_COORDINATOR_AGENT_ID
                    and image_generation_binding
                    and image_generation_binding.binding_ready
                ),
                image_generation_unavailable_reason=(
                    None
                    if descriptor.id == AGENT_COORDINATOR_AGENT_ID
                    and image_generation_binding
                    and image_generation_binding.binding_ready
                    else "请前往 AI 设置配置图片生成模型。"
                ),
                prompt_customized=agent_config.prompt_customized,
                enabled_tool_count=agent_config.enabled_tool_count,
                disabled_tool_count=agent_config.disabled_tool_count,
                scope=scope,
            )
        )
    return result


@router.get("/agent-catalog", response_model=list[AgentCatalogItem])
async def list_agent_catalog(
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[AgentCatalogItem]:
    """返回系统内置智能体、默认提示词与工具目录。"""

    return await AiAgentConfigService(session, user_id=current.user.id).list_agent_catalog()


@router.get("/agent-configs", response_model=list[AgentConfigItem])
async def list_agent_configs(
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[AgentConfigItem]:
    """返回当前用户的智能体有效配置。"""

    return await AiAgentConfigService(session, user_id=current.user.id).list_configs()


@router.patch("/agent-configs/{agent_id}", response_model=AgentConfigItem)
async def update_agent_config(
    agent_id: str,
    payload: AgentConfigUpdateRequest,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AgentConfigItem:
    """更新当前用户的智能体完整提示词，或恢复默认。"""

    return await AiAgentConfigService(session, user_id=current.user.id).update_agent_config(
        agent_id,
        payload,
        operator_id=current.user.id,
    )


@router.get(
    "/agent-configs/{agent_id}/code-standards",
    response_model=list[AgentCodeStandardConfigItem],
)
async def list_agent_code_standards(
    agent_id: str,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[AgentCodeStandardConfigItem]:
    """返回当前用户指定 Agent 的页面与组件代码规范。"""

    return await AiAgentConfigService(session, user_id=current.user.id).list_code_standard_configs(agent_id)


@router.patch(
    "/agent-configs/{agent_id}/code-standards/{standard_type}",
    response_model=list[AgentCodeStandardConfigItem],
)
async def update_agent_code_standard(
    agent_id: str,
    standard_type: CodeStandardType,
    payload: AgentCodeStandardUpdateRequest,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[AgentCodeStandardConfigItem]:
    """更新或恢复当前用户指定 Agent 的页面或组件代码规范。"""

    return await AiAgentConfigService(session, user_id=current.user.id).update_code_standard_config(
        agent_id,
        standard_type,
        payload,
        operator_id=current.user.id,
    )


@router.patch("/agent-configs/{agent_id}/tools/{tool_key}", response_model=AgentConfigItem)
async def update_agent_tool_config(
    agent_id: str,
    tool_key: str,
    payload: AgentToolConfigUpdateRequest,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AgentConfigItem:
    """更新当前用户的单个工具开关与工具提示词覆盖，或恢复工具默认配置。"""

    return await AiAgentConfigService(session, user_id=current.user.id).update_tool_config(
        agent_id,
        tool_key,
        payload,
        operator_id=current.user.id,
    )


@router.get("/sessions", response_model=list[AgentSessionItem])
async def list_agent_sessions(
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> list[AgentSessionItem]:
    """列出工作空间内未归档的 Agent 会话。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    return await AgentSessionFacade(app=request.app, current=current, session=session).list_sessions(
        agent_id=agent_id,
        workspace_id=workspace_id,
    )


@router.post("/sessions", response_model=AgentSessionItem, status_code=201)
async def create_agent_session(
    payload: CreateAgentSessionRequest,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AgentSessionItem:
    """创建一个固定绑定工作空间的 Agent 会话。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=payload.workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(payload.agent_id)
    _ensure_agent_launch_available(descriptor, scope)
    session_name = payload.session_name or descriptor.default_session_name
    return await AgentSessionFacade(app=request.app, current=current, session=session).create_session(
        agent_id=payload.agent_id,
        workspace_id=payload.workspace_id,
        focus_mode=payload.focus_mode,
        pinned_project_id=payload.pinned_project_id,
        work_scope_mode=payload.work_scope_mode,
        allowed_project_ids=payload.allowed_project_ids,
        session_name=session_name,
        llm_config_id=payload.llm_config_id,
    )


@router.patch("/sessions/{session_id}", response_model=AgentSessionItem)
async def rename_agent_session(
    session_id: str,
    payload: RenameAgentSessionRequest,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> AgentSessionItem:
    """重命名或自动命名当前页面范围内的 Agent 会话。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    runtime_context = await _build_runtime_context(session=session, scope=scope)
    return await AgentSessionFacade(app=request.app, current=current, session=session).rename_session(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
        session_name=payload.session_name,
        autogenerate=payload.autogenerate,
        runtime_context=runtime_context,
    )


@router.patch("/sessions/{session_id}/preferences", response_model=AgentSessionItem)
async def update_agent_session_preferences(
    session_id: str,
    payload: UpdateAgentSessionPreferencesRequest,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> AgentSessionItem:
    """更新仅对后续 Run 生效的焦点模式和项目工作集。"""

    return await AgentSessionFacade(app=request.app, current=current, session=session).update_session_preferences(
        session_id=session_id,
        agent_id=agent_id,
        workspace_id=workspace_id,
        focus_mode=payload.focus_mode,
        pinned_project_id=payload.pinned_project_id,
        work_scope_mode=payload.work_scope_mode,
        allowed_project_ids=payload.allowed_project_ids,
    )


@router.get("/sessions/{session_id}/messages", response_model=list[AgentMessageItem])
async def get_agent_session_messages(
    session_id: str,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> list[AgentMessageItem]:
    """读取当前页面范围下的 Agent 会话消息。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    return await AgentSessionFacade(app=request.app, current=current, session=session).get_messages(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
    )


@router.get("/sessions/{session_id}/runtime", response_model=AgentSessionRuntimeSnapshot)
async def get_agent_session_runtime(
    session_id: str,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> AgentSessionRuntimeSnapshot:
    """返回当前会话的完整运行时快照，供 Editor 刷新后恢复状态。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    runtime_context = await _build_runtime_context(session=session, scope=scope)
    return await AgentSessionFacade(app=request.app, current=current, session=session).get_runtime_snapshot(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
        runtime_context=runtime_context,
    )


@router.post("/sessions/{session_id}/attachments/images", response_model=AgentImageAttachmentItem, status_code=201)
async def upload_agent_image_attachment(
    session_id: str,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    file: Annotated[UploadFile, File(...)],
    agent_id: str = "agent-coordinator",
) -> AgentImageAttachmentItem:
    """上传一张会话图片附件，供后续 Agent run 作为视觉输入。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    await AgentSessionFacade(app=request.app, current=current, session=session).ensure_session_access(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
    )
    return await AgentImageAttachmentService(session, user_id=current.user.id).upload_image_attachment(
        workspace_id=scope.workspace_id,
        session_id=session_id,
        file=file,
        operator_id=current.user.id,
    )


@router.get("/attachments/images/{attachment_id}/content")
async def get_agent_image_attachment_content_by_id(
    attachment_id: int,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    """返回当前用户可访问的图片附件原始内容，用于统一缩略图预览。"""

    attachment, content = await AgentImageAttachmentService(
        session,
        user_id=current.user.id,
    ).read_attachment_content_by_id(attachment_id=attachment_id)
    return Response(content=content, media_type=attachment.content_type)


@router.get("/sessions/{session_id}/attachments/images/{attachment_id}/content")
async def get_agent_image_attachment_content(
    session_id: str,
    attachment_id: int,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> Response:
    """返回会话图片附件原始内容，用于登录态下的缩略图预览。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    await AgentSessionFacade(app=request.app, current=current, session=session).ensure_session_access(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
    )
    attachment, content = await AgentImageAttachmentService(
        session,
        user_id=current.user.id,
    ).read_attachment_content(
        workspace_id=scope.workspace_id,
        session_id=session_id,
        attachment_id=attachment_id,
    )
    return Response(content=content, media_type=attachment.content_type)


@router.delete("/sessions/{session_id}/attachments/images/{attachment_id}", response_model=MessageResponse)
async def delete_agent_image_attachment(
    session_id: str,
    attachment_id: int,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> MessageResponse:
    """软删除会话图片附件。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    await AgentSessionFacade(app=request.app, current=current, session=session).ensure_session_access(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
    )
    await AgentImageAttachmentService(session, user_id=current.user.id).archive_attachment(
        workspace_id=scope.workspace_id,
        session_id=session_id,
        attachment_id=attachment_id,
        operator_id=current.user.id,
    )
    return MessageResponse(message="图片附件已删除。")


@router.post("/sessions/{session_id}/attachments/images/{attachment_id}/promote", response_model=AgentImageAttachmentItem)
async def promote_agent_image_attachment(
    session_id: str,
    attachment_id: int,
    payload: AgentImageAttachmentPromoteRequest,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> AgentImageAttachmentItem:
    """把会话图片附件保存为工作空间 image 资源。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    await AgentSessionFacade(app=request.app, current=current, session=session).ensure_session_access(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
    )
    return await AgentImageAttachmentService(session, user_id=current.user.id).promote_attachment_to_asset(
        workspace_id=scope.workspace_id,
        session_id=session_id,
        attachment_id=attachment_id,
        name=payload.name,
        description=payload.description,
        tags=payload.tags,
        overwrite=payload.overwrite,
        operator_id=current.user.id,
    )


@router.post("/sessions/{session_id}/runs", response_model=AgentRunStartResponse, status_code=202)
async def start_agent_run(
    session_id: str,
    payload: AgentRunRequest,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> AgentRunStartResponse:
    """持久化并启动后台 Run，立即返回事件订阅游标。"""

    facade = AgentSessionFacade(app=request.app, current=current, session=session)
    session_item = await facade.ensure_session_access(
        session_id=session_id,
        agent_id=agent_id,
        workspace_id=workspace_id,
    )


    scope = await facade.resolve_run_focus(
        session_id=session_id,
        agent_id=agent_id,
        workspace_id=workspace_id,
        requested=payload.focus,
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_launch_available(descriptor, scope)
    runtime_context = await build_agent_runtime_context(
        session=session,
        scope=scope,
        work_scope_mode=session_item.work_scope_mode,
        allowed_project_ids=session_item.allowed_project_ids,
        focus_version=session_item.focus_version,
    )
    return await _prepare_and_start_background_run(
        app=request.app,
        current=current,
        facade=facade,
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
        runtime_context=runtime_context,
        payload=payload,
    )


@router.post("/sessions/{session_id}/runs/stream")
async def stream_agent_run(
    session_id: str,
    payload: AgentRunRequest,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> StreamingResponse:
    """按会话偏好解析本轮焦点，随后启动不可变焦点的流式 Run。"""

    facade = AgentSessionFacade(app=request.app, current=current, session=session)
    session_item = await facade.ensure_session_access(
        session_id=session_id,
        agent_id=agent_id,
        workspace_id=workspace_id,
    )
    scope = await facade.resolve_run_focus(
        session_id=session_id,
        agent_id=agent_id,
        workspace_id=workspace_id,
        requested=payload.focus,
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_launch_available(descriptor, scope)
    runtime_context = await build_agent_runtime_context(
        session=session,
        scope=scope,
        work_scope_mode=session_item.work_scope_mode,
        allowed_project_ids=session_item.allowed_project_ids,
        focus_version=session_item.focus_version,
    )
    run_id = payload.run_id or str(uuid4())
    start_response = await _prepare_and_start_background_run(
        app=request.app,
        current=current,
        facade=facade,
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
        runtime_context=runtime_context,
        payload=payload.model_copy(update={"run_id": run_id}),
    )
    return StreamingResponse(
        facade.resume_raw_sse(
            run_id=start_response.run_id,
            session_id=session_id,
            agent_id=agent_id,
            scope=scope,
            event_index=-1,
        ),
        media_type="text/event-stream",
        headers={"X-Agent-Run-Id": start_response.run_id},
    )


@router.get("/sessions/{session_id}/runs/{run_id}/events/stream")
async def stream_agent_run_events(
    session_id: str,
    run_id: str,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
    event_index: int = -1,
) -> StreamingResponse:
    """按平台 event_index 订阅或回放指定 run 的事件流。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    await AgentSessionFacade(app=request.app, current=current, session=session).ensure_session_access(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
    )
    return StreamingResponse(
        AgentSessionFacade(app=request.app, current=current, session=session).resume_raw_sse(
            run_id=run_id,
            session_id=session_id,
            agent_id=agent_id,
            scope=scope,
            event_index=event_index,
        ),
        media_type="text/event-stream",
    )


@router.get("/runs/{run_id}/events")
async def stream_agent_run_events_by_run(
    run_id: str,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    request: Request,
) -> StreamingResponse:
    """旧 run-id 事件接口已废弃；新链路需要带 session/scope 的 resume。"""

    _ = run_id, current, session, request
    raise AppException(status_code=410, code="AI_RUN_EVENTS_DEPRECATED", detail="请使用会话范围内的运行事件接口。")


@router.post("/runs/{run_id}/continue")
async def continue_agent_run_by_run_id(
    run_id: str,
    payload: AgentContinueRunRequest,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    request: Request,
) -> AgentRunStartResponse:
    """旧 run-id continue 接口已废弃；新链路使用会话范围的流式 continue。"""

    _ = run_id, payload, current, session, request
    raise AppException(status_code=410, code="AI_RUN_CONTINUE_DEPRECATED", detail="请使用会话范围内的流式继续接口。")


@router.post("/runs/{run_id}/cancel", response_model=AgentCancelRunResponse)
async def cancel_agent_run_by_run_id(
    run_id: str,
    payload: AgentCancelRunRequest,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    request: Request,
) -> AgentCancelRunResponse:
    """旧 run-id cancel 接口已废弃；新链路使用会话范围的 cancel。"""

    _ = run_id, payload, current, session, request
    raise AppException(status_code=410, code="AI_RUN_CANCEL_DEPRECATED", detail="请使用会话范围内的取消接口。")


@router.get("/sessions/{session_id}/active-run", response_model=AgentActiveRunItem | None)
async def get_agent_session_active_run(
    session_id: str,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> AgentActiveRunItem | None:
    """读取当前会话最近一次平台 run 状态。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    runtime_context = await _build_runtime_context(session=session, scope=scope)
    facade = AgentSessionFacade(app=request.app, current=current, session=session)
    return await facade.get_active_run(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
        runtime_context=runtime_context,
    )


@router.get("/sessions/{session_id}/context-status", response_model=AgentContextStatusItem)
async def get_agent_session_context_status(
    session_id: str,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> AgentContextStatusItem:
    """读取当前会话上下文预算、压缩状态与摘要详情。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    runtime_context = await _build_runtime_context(session=session, scope=scope)
    facade = AgentSessionFacade(app=request.app, current=current, session=session)
    return await facade.get_context_status(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
        runtime_context=runtime_context,
    )


@router.post("/sessions/{session_id}/active-run/cancel", response_model=AgentCancelRunResponse)
async def cancel_agent_session_active_run(
    session_id: str,
    payload: AgentCancelRunRequest,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> AgentCancelRunResponse:
    """取消当前会话中未结束的平台 run。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_available(descriptor, scope)
    return await AgentSessionFacade(app=request.app, current=current, session=session).cancel_active_run(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
        force=payload.force,
        tool_call_id=payload.tool_call_id,
    )


@router.post(
    "/sessions/{session_id}/active-run/continue",
    response_model=AgentRunStartResponse,
    status_code=202,
)
async def continue_agent_session_active_run(
    session_id: str,
    payload: AgentContinueRunRequest,
    workspace_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agent_id: str = "agent-coordinator",
) -> AgentRunStartResponse:
    """提交 paused Run 的后台继续阶段，并立即返回订阅游标。"""

    scope = await _resolve_scope_context(
        session=session,
        user_id=current.user.id,
        workspace_id=workspace_id,
        scope_type="workspace",
        source="editor-workspace",
    )
    descriptor = _get_agent_registry(request).get_descriptor(agent_id)
    _ensure_agent_launch_available(descriptor, scope)
    facade = AgentSessionFacade(app=request.app, current=current, session=session)
    runtime_context = await _build_runtime_context(session=session, scope=scope)
    active_run = await facade.get_active_run(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
        runtime_context=runtime_context,
    )
    if active_run is None or active_run.status != "paused":
        raise AppException(status_code=409, code="AI_SESSION_RUN_NOT_PAUSED", detail="当前会话没有待继续的智能体运行。")
    scope = active_run.focus
    runtime_context = await build_agent_runtime_context(
        session=session,
        scope=scope,
        work_scope_mode=active_run.work_scope_mode,
        allowed_project_ids=active_run.allowed_project_ids,
        focus_version=active_run.focus_version,
    )
    # 在返回 202 前完成 requirement/tool_call_id 校验；真正执行仍由独立会话重新加载权威状态。
    await facade.prepare_continue_active_raw_sse(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
        runtime_context=runtime_context,
        tool_execution=payload.tool_execution,
        decision=payload.decision,
        note=payload.note,
        feedback_selections=payload.feedback_selections,
    )
    manager = getattr(request.app.state, "agent_background_run_manager", None)
    if not isinstance(manager, AgentBackgroundRunManager):
        raise AppException(status_code=503, code="AI_BACKGROUND_RUNNER_UNAVAILABLE", detail="智能体后台执行器未启动。")
    reserved_lock = await facade.reserve_continue_slot(session_id=session_id, agent_id=agent_id)
    try:
        await manager.wait(active_run.run_id)
    except BaseException:
        if reserved_lock.locked():
            reserved_lock.release()
        raise

    async def worker() -> None:
        """使用独立数据库会话恢复 deferred tool 结果并继续模型运行。"""

        async with get_session_factory()() as background_session:
            background_facade = AgentSessionFacade(
                app=request.app,
                current=current,
                session=background_session,
            )
            try:
                event_stream = await background_facade.prepare_continue_active_raw_sse(
                    session_id=session_id,
                    agent_id=agent_id,
                    scope=scope,
                    runtime_context=runtime_context,
                    tool_execution=payload.tool_execution,
                    decision=payload.decision,
                    note=payload.note,
                    feedback_selections=payload.feedback_selections,
                    interruption_code="AI_RUN_PROCESS_STOPPED",
                    interruption_message="Backend 已停止，当前智能体运行未继续执行。",
                    reserved_lock=reserved_lock,
                )
                async for _ in event_stream:
                    pass
            finally:
                if reserved_lock.locked():
                    reserved_lock.release()

    try:
        await manager.start(
            run_id=active_run.run_id,
            session_id=session_id,
            agent_id=agent_id,
            worker_factory=worker,
        )
    except ValueError as exc:
        if reserved_lock.locked():
            reserved_lock.release()
        raise AppException(status_code=409, code="AI_SESSION_RUN_ACTIVE", detail="当前会话已有运行中的智能体任务。") from exc
    except RuntimeError as exc:
        if reserved_lock.locked():
            reserved_lock.release()
        raise AppException(status_code=503, code="AI_BACKGROUND_RUNNER_UNAVAILABLE", detail="智能体后台执行器正在停止。") from exc
    return AgentRunStartResponse(
        run_id=active_run.run_id,
        session_id=session_id,
        status="running",
        event_index=active_run.event_index,
    )


async def _prepare_and_start_background_run(
    *,
    app: FastAPI,
    current: AuthContext,
    facade: AgentSessionFacade,
    session_id: str,
    agent_id: str,
    scope: AgentScopeContext,
    runtime_context: AgentRuntimeContext,
    payload: AgentRunRequest,
) -> AgentRunStartResponse:
    """持久化新 Run，并用独立数据库会话提交给应用级后台管理器。"""

    run_id = payload.run_id or str(uuid4())
    response, created = await facade.prepare_background_run(
        session_id=session_id,
        agent_id=agent_id,
        scope=scope,
        message=payload.message,
        runtime_context=runtime_context,
        image_attachment_ids=payload.image_attachment_ids,
        run_id=run_id,
        llm_config_id=payload.llm_config_id,
        reasoning=payload.reasoning,
    )
    if not created:
        return response

    manager = getattr(app.state, "agent_background_run_manager", None)
    if not isinstance(manager, AgentBackgroundRunManager):
        await facade.fail_background_run_start(
            run_id=run_id,
            code="AI_BACKGROUND_RUNNER_UNAVAILABLE",
            message="智能体后台执行器未启动。",
        )
        raise AppException(status_code=503, code="AI_BACKGROUND_RUNNER_UNAVAILABLE", detail="智能体后台执行器未启动。")

    async def worker() -> None:
        """为 Run 创建独立事务边界，避免依赖请求生命周期。"""

        async with get_session_factory()() as background_session:
            await AgentSessionFacade(
                app=app,
                current=current,
                session=background_session,
            ).execute_background_run(run_id=run_id, runtime_context=runtime_context)

    try:
        await manager.start(
            run_id=run_id,
            session_id=session_id,
            agent_id=agent_id,
            worker_factory=worker,
        )
    except ValueError as exc:
        await facade.fail_background_run_start(
            run_id=run_id,
            code="AI_SESSION_RUN_ACTIVE",
            message="当前会话已有运行中的智能体任务。",
        )
        raise AppException(status_code=409, code="AI_SESSION_RUN_ACTIVE", detail="当前会话已有运行中的智能体任务。") from exc
    except RuntimeError as exc:
        await facade.fail_background_run_start(
            run_id=run_id,
            code="AI_BACKGROUND_RUNNER_UNAVAILABLE",
            message="智能体后台执行器正在停止。",
        )
        raise AppException(status_code=503, code="AI_BACKGROUND_RUNNER_UNAVAILABLE", detail="智能体后台执行器正在停止。") from exc
    return response


async def _resolve_scope_context(
    *,
    session: AsyncSession,
    user_id: int,
    workspace_id: int,
    project_id: int | None = None,
    page_id: int | None = None,
    component_id: int | None = None,
    scope_type: Literal["workspace", "project", "page", "component"] | None = None,
    source: str = "editor-page-detail",
) -> AgentScopeContext:
    """校验泛化业务范围归属，并返回标准化 scope。"""

    workspace = await WorkspaceRepository(session).get_by_id(workspace_id)
    if workspace is None:
        raise AppException(status_code=404, code="WORKSPACE_NOT_FOUND", detail="工作空间不存在。")
    if not await WorkspaceRepository(session).has_active_member(workspace_id=workspace_id, user_id=user_id):
        raise AppException(status_code=403, code="WORKSPACE_ACCESS_DENIED", detail="无权访问该工作空间。")

    resolved_scope_type = scope_type or _infer_scope_type(project_id=project_id, page_id=page_id, component_id=component_id)
    resolved_project_id = project_id
    resolved_page_id = page_id
    resolved_component_id = component_id
    resolved_workspace_name = workspace.name
    resolved_project_name: str | None = None
    resolved_page_title: str | None = None
    resolved_component_name: str | None = None

    if page_id is not None:
        page_item = await PageService(session).get(page_id)
        if page_item.workspace_id is None or page_item.project_id is None:
            raise AppException(
                status_code=409,
                code="AI_PAGE_SCOPE_INCOMPLETE",
                detail="当前页面尚未绑定项目或工作空间，暂不支持内容助手。",
            )
        if page_item.workspace_id != workspace_id:
            raise AppException(
                status_code=403,
                code="AI_PAGE_SCOPE_DENIED",
                detail="当前页面与传入的工作空间范围不匹配。",
            )
        if project_id is not None and page_item.project_id != project_id:
            raise AppException(
                status_code=403,
                code="AI_PAGE_SCOPE_DENIED",
                detail="当前页面与传入的项目范围不匹配。",
            )
        resolved_project_id = page_item.project_id
        resolved_page_id = page_item.id
        resolved_page_title = page_item.title
        resolved_workspace_name = page_item.workspace_name or resolved_workspace_name
        resolved_project_name = page_item.project_name

    if resolved_project_id is not None:
        project = await ProjectService(session).get(resolved_project_id)
        if project.workspace_id != workspace_id:
            raise AppException(
                status_code=403,
                code="AI_PROJECT_SCOPE_DENIED",
                detail="当前项目与传入的工作空间范围不匹配。",
            )
        resolved_project_name = project.name
        resolved_workspace_name = project.workspace_name or resolved_workspace_name

    if component_id is not None:
        component = await WorkspaceComponentService(session).get(component_id)
        if component.workspace_id != workspace_id:
            raise AppException(
                status_code=403,
                code="AI_COMPONENT_SCOPE_DENIED",
                detail="当前组件与传入的工作空间范围不匹配。",
            )
        resolved_component_id = component.id
        resolved_component_name = component.name
        resolved_workspace_name = component.workspace_name or resolved_workspace_name

    if resolved_scope_type == "project" and resolved_project_id is None:
        raise AppException(
            status_code=409,
            code="AI_PROJECT_SCOPE_REQUIRED",
            detail="当前智能体范围缺少项目 ID。",
        )
    if resolved_scope_type == "page" and resolved_page_id is None:
        raise AppException(
            status_code=409,
            code="AI_PAGE_SCOPE_REQUIRED",
            detail="当前智能体范围缺少页面 ID。",
        )
    if resolved_scope_type == "component" and resolved_component_id is None:
        raise AppException(
            status_code=409,
            code="AI_COMPONENT_SCOPE_REQUIRED",
            detail="当前智能体范围缺少组件 ID。",
        )
    return AgentScopeContext(
        scope_type=resolved_scope_type,
        workspace_id=workspace_id,
        project_id=resolved_project_id,
        page_id=resolved_page_id,
        component_id=resolved_component_id,
        workspace_name=resolved_workspace_name,
        project_name=resolved_project_name,
        page_title=resolved_page_title,
        component_name=resolved_component_name,
        source=source,
    )


async def _build_runtime_context(*, session: AsyncSession, scope: AgentScopeContext) -> AgentRuntimeContext:
    """根据泛化 scope 补齐运行时上下文，供 Agent 提示词和工具预览使用。"""

    return await build_agent_runtime_context(session=session, scope=scope)


def _infer_scope_type(
    *,
    project_id: int | None,
    page_id: int | None,
    component_id: int | None,
) -> Literal["workspace", "project", "page", "component"]:
    """从旧查询参数推断 scope_type，兼容旧调用。"""

    if page_id is not None:
        return "page"
    if component_id is not None:
        return "component"
    if project_id is not None:
        return "project"
    return "workspace"


def _is_agent_available(descriptor: RegisteredAgentDescriptor, scope: AgentScopeContext) -> bool:
    """判断智能体在当前路由上下文下是否可用。"""

    return _resolve_unavailable_reason(descriptor, scope) is None


def _ensure_agent_available(descriptor: RegisteredAgentDescriptor, scope: AgentScopeContext) -> None:
    """校验读取类接口所需的基础智能体上下文。"""

    unavailable_reason = _resolve_base_unavailable_reason(descriptor, scope)
    if unavailable_reason:
        raise AppException(
            status_code=409,
            code="AI_AGENT_SCOPE_UNAVAILABLE",
            detail=unavailable_reason,
        )


def _ensure_agent_launch_available(descriptor: RegisteredAgentDescriptor, scope: AgentScopeContext) -> None:
    """在创建会话或启动运行前校验智能体启动上下文是否完整。"""

    unavailable_reason = _resolve_unavailable_reason(descriptor, scope)
    if unavailable_reason:
        raise AppException(
            status_code=409,
            code="AI_AGENT_SCOPE_UNAVAILABLE",
            detail=unavailable_reason,
        )


def _resolve_unavailable_reason(descriptor: RegisteredAgentDescriptor, scope: AgentScopeContext) -> str | None:
    """返回智能体不可用原因；可用时返回 None。"""

    base_reason = _resolve_base_unavailable_reason(descriptor, scope)
    if base_reason:
        return base_reason
    return None


def _resolve_base_unavailable_reason(descriptor: RegisteredAgentDescriptor, scope: AgentScopeContext) -> str | None:
    """返回读取类接口也必须满足的基础不可用原因。"""

    if descriptor.id == AGENT_COORDINATOR_AGENT_ID and scope.workspace_id is None:
        return "当前路由缺少 workspace_id，智能体不可用。"
    return None


def _resolve_required_llm_slots(registry: AgentRegistry, descriptor: RegisteredAgentDescriptor) -> tuple[str, ...]:
    """返回统一助手入口运行前必须绑定的模型槽位。"""

    slots = [descriptor.llm_slot] if descriptor.llm_slot else []
    return tuple(dict.fromkeys(slots))


def _get_agent_registry(request: Request) -> AgentRegistry:
    """从应用状态中读取已初始化的 Agent 注册表。"""

    registry = getattr(request.app.state, "ai_registry", None)
    if registry is None:
        raise RuntimeError("AI registry is not initialized.")
    return registry
