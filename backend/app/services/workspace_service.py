"""文件功能：封装工作空间的列表、创建、更新和删除业务规则。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.workspace_revocation import revoke_jobs
from app.core.code_generator import CODE_PREFIX_WORKSPACE, create_with_generated_code
from app.core.exceptions import AppException
from app.core.time_utils import utc_now
from app.models.workspace import Workspace, WorkspaceMember
from app.models.membership import WorkspaceInvitation
from app.models.user import User
from app.core.config import get_settings
from app.repositories.membership_repository import person, revoke_pending
from app.services.workspace_access import permissions, require_access
from app.repositories.workspace_repository import WorkspaceRepository
from app.schemas.common import ListQuery, PagedResponse
from app.schemas.workspace import WorkspaceCreateRequest, WorkspaceItem, WorkspaceUpdateRequest
from app.services.workspace_theme_service import WorkspaceThemeService
from app.services.workspace_style_service import WorkspaceStyleService


class WorkspaceService:
    """工作空间服务，负责业务校验和仓储协调。"""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = WorkspaceRepository(session)
        self.workspace_theme_service = WorkspaceThemeService(session)
        self.workspace_style_service = WorkspaceStyleService(session)

    async def list(self, query: ListQuery, *, user_id: int, relation: str | None = None) -> PagedResponse[WorkspaceItem]:
        """查询当前用户可访问的工作空间列表并转换为标准分页响应。"""

        items, total = await self.repository.list(query, user_id=user_id, relation=relation)
        return PagedResponse[WorkspaceItem](
            items=await self.project_items(items, user_id),
            total=total,
            page=query.page,
            page_size=query.page_size,
        )

    async def get(self, workspace_id: int, *, user_id: int) -> WorkspaceItem:
        """获取当前用户可访问的指定工作空间信息。"""

        workspace, _, _ = await require_access(self.session, workspace_id, user_id, "summary", archived=True)
        return (await self.project_items([workspace], user_id))[0]

    async def create(self, payload: WorkspaceCreateRequest, operator_id: int) -> WorkspaceItem:
        """创建工作空间，code 由系统自动生成。"""

        async def write_workspace(code: str) -> Workspace:
            """使用指定编码创建工作空间并初始化默认主题。"""

            workspace = Workspace(
                code=code,
                name=payload.name,
                description=payload.description,
                status=payload.status.value,
                created_by=operator_id,
                updated_by=operator_id,
            )
            await self.repository.create(workspace)
            await self.repository.create_owner_member(
                workspace_id=workspace.id,
                user_id=operator_id,
                operator_id=operator_id,
            )
            await self.workspace_theme_service.create_default_theme_for_workspace(workspace, operator_id)
            await self.workspace_style_service.create_default_style_for_workspace(workspace, operator_id)
            return workspace

        workspace = await create_with_generated_code(
            self.session,
            Workspace,
            CODE_PREFIX_WORKSPACE,
            write_workspace,
        )
        await self.session.refresh(workspace)
        return (await self.project_items([workspace], operator_id))[0]

    async def update(self, workspace_id: int, payload: WorkspaceUpdateRequest, operator_id: int) -> WorkspaceItem:
        """更新工作空间元数据，编码不可修改。"""

        workspace, _, _ = await require_access(self.session, workspace_id, operator_id, "manage", lock=True, archived=True)
        if workspace.status != "active" and payload.model_dump(exclude_unset=True) != {"status": "active"}:
            raise AppException(409, "WORKSPACE_ARCHIVED", "请先恢复工作空间。")

        if payload.name is not None:
            workspace.name = payload.name
        if payload.description is not None:
            workspace.description = payload.description
        if payload.status is not None and payload.status.value != workspace.status:
            await revoke_jobs(self.session, wid=workspace_id)
            workspace.access_version += 1
            await revoke_pending(self.session, WorkspaceInvitation.workspace_id == workspace_id)
            workspace.status = payload.status.value
        if payload.default_theme_key is not None:
            workspace.default_theme_key = await self.workspace_theme_service.ensure_theme_key_exists(
                workspace_id,
                payload.default_theme_key,
            )

        workspace.updated_by = operator_id
        await self.session.commit()
        await self.session.refresh(workspace)
        return (await self.project_items([workspace], operator_id))[0]

    async def touch(self, workspace_id: int, *, user_id: int) -> WorkspaceItem:
        """更新当前用户可访问工作空间的最后访问时间。"""

        workspace, member, _ = await require_access(self.session, workspace_id, user_id, lock=True)
        member.last_opened_at = utc_now()
        await self.session.commit()
        await self.session.refresh(workspace)
        return (await self.project_items([workspace], user_id))[0]

    async def delete(self, workspace_id: int, *, user_id: int) -> None:
        """删除当前用户可访问的工作空间前先校验是否仍有有效项目。"""

        workspace, _, _ = await require_access(self.session, workspace_id, user_id, "manage", lock=True, archived=True)
        if await self.session.scalar(select(WorkspaceMember.id).where(
                WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.status == "active",
                WorkspaceMember.user_id != user_id)) or await self.session.scalar(select(WorkspaceInvitation.id).where(
                WorkspaceInvitation.workspace_id == workspace_id, WorkspaceInvitation.status == "pending",
                WorkspaceInvitation.expires_at > utc_now())):
            raise AppException(409, "WORKSPACE_HAS_COLLABORATORS", "请先移除其他成员并撤回邀请。")
        workspace.access_version += 1
        if await self.repository.has_active_projects(workspace_id):
            raise AppException(status_code=409, code="WORKSPACE_HAS_PROJECTS", detail="当前工作空间下仍有项目，无法删除。")

        await revoke_jobs(self.session, wid=workspace_id)
        workspace.deleted_at = utc_now()
        await self.session.commit()

    async def ensure_access(self, workspace_id: int, *, user_id: int) -> Workspace:
        """校验用户是工作空间成员，并返回未删除工作空间。"""

        workspace, _, _ = await require_access(self.session, workspace_id, user_id, self.session.info.get("workspace_action", "read"))
        return workspace

    async def ensure_move(self, source: int, target: int, user_id: int) -> None:
        """个人空间沿用既有移动语义，涉及协作的对象必须通过包导入重建。"""
        if source == target:
            return
        for wid in sorted({source, target}):
            space, member, _ = await require_access(self.session, wid, user_id, "edit")
            if space.collaboration_started_at or member.role != "owner":
                raise AppException(409, "WORKSPACE_MOVE_UNSUPPORTED", "协作空间暂不支持直接迁移，请使用导出和导入。")

    async def project_items(self, spaces: list[Workspace], user_id: int, *, external: bool = False) -> list[WorkspaceItem]:
        """一批加载个人关系、所有者与人数，禁止向外部令牌投影内部动作。"""
        if not spaces:
            return []
        members = await self.session.execute(select(WorkspaceMember, User).join(User).where(
            WorkspaceMember.workspace_id.in_([w.id for w in spaces]), WorkspaceMember.status == "active",
        ).execution_options(populate_existing=True))
        owners, counts, own = {}, {}, {}
        for member, user in members:
            key = member.workspace_id
            counts[key] = counts.get(key, 0) + 1
            if member.role == "owner":
                owners[key] = person(user)
            if user.id == user_id:
                own[key] = member
        items = []
        for space in spaces:
            if space.id not in own:
                continue
            me = own[space.id]
            item = WorkspaceItem.model_validate(space)
            item.my_role = me.role
            item.last_opened_at = me.last_opened_at
            if not external:
                item.my_membership_revision = me.revision
                item.permissions = list(permissions(me.role, space.status))
                item.collaboration_enabled = get_settings().workspace_collaboration_enabled
                item.owner_summary = owners.get(space.id)
                item.member_count = counts[space.id]
            if space.status != "active":
                item.description = item.default_theme_key = None
            items.append(item)
        return items
