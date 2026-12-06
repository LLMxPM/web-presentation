"""文件功能：保护主题绑定字体族的最后一个可用字体面，避免移动后留下空引用。"""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppException
from app.db.tx import acquire_row_write_lock
from app.models.asset import WorkspaceAsset
from app.models.enums import AssetType, RecordStatus
from app.models.font import WorkspaceFontConfig, WorkspaceFontFamily
from app.models.workspace_theme import WorkspaceTheme


async def is_last_referenced_font_face_readonly(
    session: AsyncSession,
    face: WorkspaceFontConfig,
) -> bool:
    """只读判断给定字体面是否为被主题引用字体族的最后一个可用 face，不获取行写锁。"""

    if face.status != RecordStatus.ACTIVE.value:
        return False
    return int(face.id) in await list_last_referenced_font_face_ids_readonly(
        session,
        int(face.workspace_id),
        [face],
    )


async def list_last_referenced_font_face_ids_readonly(
    session: AsyncSession,
    workspace_id: int,
    faces: Sequence[WorkspaceFontConfig],
) -> set[int]:
    """批量只读判断一组字体面中哪些是主题所绑定字体族的最后一个可用 face，零写锁且无 N+1。"""

    active_faces = [face for face in faces if face.status == RecordStatus.ACTIVE.value]
    if not active_faces:
        return set()

    family_ids = sorted({int(face.family_id) for face in active_faces})
    theme_rows = (
        await session.execute(
            select(
                WorkspaceTheme.heading_font_family_id,
                WorkspaceTheme.body_font_family_id,
                WorkspaceTheme.code_font_family_id,
            )
            .where(WorkspaceTheme.workspace_id == workspace_id, WorkspaceTheme.deleted_at.is_(None))
            .where(
                WorkspaceTheme.heading_font_family_id.in_(family_ids)
                | WorkspaceTheme.body_font_family_id.in_(family_ids)
                | WorkspaceTheme.code_font_family_id.in_(family_ids)
            )
        )
    ).all()

    target_family_set = set(family_ids)
    referenced_family_ids: set[int] = set()
    for heading_id, body_id, code_id in theme_rows:
        for fid in (heading_id, body_id, code_id):
            if fid is not None and int(fid) in target_family_set:
                referenced_family_ids.add(int(fid))
    if not referenced_family_ids:
        return set()

    sibling_rows = (
        await session.execute(
            select(WorkspaceFontConfig.family_id, WorkspaceFontConfig.id)
            .join(WorkspaceAsset, WorkspaceFontConfig.asset_id == WorkspaceAsset.id)
            .where(
                WorkspaceFontConfig.workspace_id == workspace_id,
                WorkspaceFontConfig.family_id.in_(sorted(referenced_family_ids)),
                WorkspaceFontConfig.status == RecordStatus.ACTIVE.value,
                WorkspaceAsset.workspace_id == workspace_id,
                WorkspaceAsset.asset_type == AssetType.FONT.value,
                WorkspaceAsset.status == RecordStatus.ACTIVE.value,
                WorkspaceAsset.archived_at.is_(None),
                WorkspaceAsset.source_asset_id.is_(None),
                WorkspaceAsset.history_kind.is_(None),
            )
        )
    ).all()

    usable_face_ids_by_family: dict[int, set[int]] = {}
    for family_id, face_id in sibling_rows:
        usable_face_ids_by_family.setdefault(int(family_id), set()).add(int(face_id))

    result: set[int] = set()
    for face in active_faces:
        family_id = int(face.family_id)
        if family_id not in referenced_family_ids:
            continue
        usable_siblings = usable_face_ids_by_family.get(family_id, set()) - {int(face.id)}
        if not usable_siblings:
            result.add(int(face.id))
    return result


async def is_last_referenced_font_face(
    session: AsyncSession, face: WorkspaceFontConfig, *, target_family_id: int | None = None,
) -> bool:
    """锁定来源族后判断是否为主题必需的最后一个可用 face，供移动、停用与删除共享。"""

    # 来源/目标按 ID 顺序锁定，避免两个方向相反的移动交叉等待。
    family_ids = {face.family_id}
    if target_family_id is not None:
        family_ids.add(target_family_id)
    for family_id in sorted(family_ids):
        await acquire_row_write_lock(session, WorkspaceFontFamily, family_id)
    return await is_last_referenced_font_face_readonly(session, face)


async def ensure_font_face_can_leave_family(
    session: AsyncSession, face: WorkspaceFontConfig, *, target_family_id: int | None = None,
) -> None:
    """拒绝移走或停用主题所需的最后一个可用 face，失败交由调用方整体回滚。"""

    if await is_last_referenced_font_face(session, face, target_family_id=target_family_id):
        raise AppException(
            status_code=409, code="FONT_CONFIG_IN_USE",
            detail="该字体是主题所绑定字体族的最后一个可用文件，请先切换主题字体后再移动或停用。",
        )
