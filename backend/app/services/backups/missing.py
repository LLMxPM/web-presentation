"""文件功能：仅允许逐项确认备份遇到且复核仍缺失的历史引用，永不删除源文件。"""

import asyncio
import logging

from sqlalchemy import select

from app.core.config import get_settings
from app.core.time_utils import utc_now
from app.models.ai_agent_attachment import AiAgentImageAttachment
from app.models.ai_agent_runtime import AiAgentRun
from app.models.asset import WorkspaceAsset
from app.services.workspace_access import require_access, verify_grant

from .crypto import BackupError
from .objects import MissingSource, Source
from .vault import Vault, safe_name

logger = logging.getLogger(__name__)
MISSING = "missing_confirmed"


def recorded(settings, job_id, record):
    """只接受本机已认证任务记录中的选项，防止传入任意对象路径。"""
    from .manager import logbook

    vault = Vault.configured(settings, allow_setup=True)
    with vault.exclusive():
        return any(
            job.id == job_id and job.status == "failed" and record in job.missing
            for job in logbook(vault)
        )


async def abandon(session, manager, job_id, record, operator):
    """平台管理员确认一次失败记录；二次核查实际对象状态及事务内记录身份。"""
    settings = get_settings()
    async with manager.guard:
        manager.ensure_idle()
        if not await asyncio.to_thread(recorded, settings, job_id, record):
            raise BackupError("缺失记录已过期，请重新备份。")
        history = record.kind == "history"
        model = WorkspaceAsset if history else AiAgentImageAttachment

        async def lookup():
            """历史状态或摘要有变化时拒绝迟到的确认。"""
            row = await session.scalar(
                select(model)
                .where(model.id == record.record_id)
                .execution_options(populate_existing=True)
            )
            if not row or row.workspace_id != record.workspace_id:
                raise BackupError("记录已变化。")
            if history:
                if (
                    not row.source_asset_id
                    or row.status != "archived"
                    or row.history_kind != "write_snapshot"
                    or row.file_hash != record.digest
                ):
                    raise BackupError("仅允许放弃已丢失的历史副本。")
                return row, safe_name(f"assets/{row.workspace_id}/{row.file_name}")
            if row.sha256 != record.digest or not (
                row.status == "archived" or (row.status == "active" and row.run_id)
            ):
                raise BackupError("仅允许放弃历史图片。")
            if row.run_id:
                run = await session.get(AiAgentRun, row.run_id, populate_existing=True)
                if not run or run.status not in {"completed", "cancelled", "failed"}:
                    raise BackupError("图片所属任务仍在进行或无法确认。")
            return row, safe_name(row.storage_key)

        _, _, grant = await require_access(
            session, record.workspace_id, operator, "manage", archived=True
        )
        _, name = await lookup()
        from app.db.tx import acquire_row_write_lock, commit_end_read

        await commit_end_read(session)
        try:
            async for _ in Source(settings).chunks(name):
                raise BackupError("原件已可读取，请重新备份。")
        except MissingSource:
            pass
        except BackupError:
            raise
        except Exception as exc:
            raise BackupError("无法核实对象状态，请先检查挂载、权限和连接。") from exc
        else:
            raise BackupError("无法确认文件缺失。")
        await verify_grant(session, grant, lock=True)
        await acquire_row_write_lock(session, model, record.record_id)
        row, current = await lookup()
        if name != current or settings is not get_settings():
            raise BackupError("存储或引用已变化，请重新检查。")
        if history:
            row.history_kind = MISSING
            row.archive_reason = (
                f"历史文件已确认放弃，操作人 {operator}，时间 {utc_now().isoformat()}"
            )
            row.revision += 1
        else:
            row.status = MISSING
            row.updated_by = operator
            row.model_url = row.model_url_expires_at = None
        await session.commit()
        logger.info(
            "管理员 %s 确认放弃缺失历史引用 %s/%s",
            operator,
            record.kind,
            record.record_id,
        )
