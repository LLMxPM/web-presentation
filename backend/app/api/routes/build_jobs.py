"""文件功能：提供项目整包构建任务的创建与查询接口。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.workspace_ticket import ticket_grant
from app.api.dependencies import get_current_user
from app.core.exceptions import AppException
from app.db.session import get_db_session
from app.schemas.project_build import (
    ProjectBuildAssetSummary,
    ProjectBuildCreateRequest,
    ProjectBuildJobAccessResponse,
    ProjectBuildJobResponse,
)
from app.services.auth_service import AuthContext
from app.services.build_artifact_download import build_artifact_download_response
from app.services.object_storage_service import ObjectStorageService
from app.services.project_build_service import ProjectBuildService
from app.services.project_service import ProjectService

router = APIRouter()


@router.get("/projects/{project_id}/build-assets", response_model=ProjectBuildAssetSummary)
async def get_project_build_asset_summary(
    project_id: int,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProjectBuildAssetSummary:
    """读取项目当前构建会包含的资源摘要。"""

    await ProjectService(session).get(project_id, user_id=current.user.id)
    return await ProjectBuildService(session).get_asset_summary(project_id)


@router.post("/projects/{project_id}/build-jobs", response_model=ProjectBuildJobResponse)
async def create_project_build_job(
    project_id: int,
    payload: ProjectBuildCreateRequest,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProjectBuildJobResponse:
    """创建项目整包构建任务；执行由 Runtime Build Worker 通过 claim API 领取。"""

    await ProjectService(session).get(project_id, user_id=current.user.id)
    service = ProjectBuildService(session)
    job = await service.create_build_job(project_id=project_id, payload=payload, created_by=current.user.id)
    # 不再同步派发 Runtime：任务保持 pending，由 Runtime Build Worker
    # POST /internal/runtime/build-jobs/claim 领取后执行并 complete。
    return ProjectBuildJobResponse.model_validate(job)


@router.get("/projects/{project_id}/build-jobs/latest", response_model=ProjectBuildJobResponse | None)
async def get_latest_project_build_job(
    project_id: int,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProjectBuildJobResponse | None:
    """读取项目最近一次构建任务。"""

    await ProjectService(session).get(project_id, user_id=current.user.id)
    job = await ProjectBuildService(session).get_latest_job(project_id)
    if job is None:
        return None
    return ProjectBuildJobResponse.model_validate(job)


@router.get("/projects/{project_id}/build-jobs", response_model=list[ProjectBuildJobResponse])
async def list_project_build_jobs(
    project_id: int,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: int = Query(default=20, ge=1, le=50),
) -> list[ProjectBuildJobResponse]:
    """读取项目最近的构建历史。"""

    await ProjectService(session).get(project_id, user_id=current.user.id)
    jobs = await ProjectBuildService(session).list_jobs(project_id, limit=limit)
    return [ProjectBuildJobResponse.model_validate(job) for job in jobs]


@router.get("/build-jobs/{job_id}", response_model=ProjectBuildJobResponse)
async def get_project_build_job(
    job_id: int,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProjectBuildJobResponse:
    """按任务 ID 查询构建状态。"""

    job = await ProjectBuildService(session).get_job_by_id(job_id)
    await ProjectService(session).get(job.project_id, user_id=current.user.id)
    return ProjectBuildJobResponse.model_validate(job)


@router.get("/projects/{project_id}/build-jobs/{job_id}/artifact")
@router.head("/projects/{project_id}/build-jobs/{job_id}/artifact", include_in_schema=False)
async def download_project_build_artifact(
    project_id: int,
    job_id: int,
    request: Request,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    """下载指定项目构建任务的归档产物。

    S3 驱动直接转发对象存储响应体，响应头不再等待整包回源；因此下载路径
    不再做整包 sha256 复核，完整性由上传阶段校验。
    """

    service = ProjectBuildService(session)
    job = await service.get_job_by_project_and_id(project_id, job_id)
    await ProjectService(session).get(job.project_id, user_id=current.user.id)
    if not job.artifact_storage_key:
        raise AppException(status_code=404, code="BUILD_ARTIFACT_NOT_FOUND", detail="当前构建任务尚未生成可下载产物。")

    return await build_artifact_download_response(
        request=request,
        storage=ObjectStorageService(),
        storage_key=job.artifact_storage_key,
        filename=f"project-{project_id}-build-{job_id}.zip",
        etag=job.artifact_sha256,
    )


@router.delete("/projects/{project_id}/build-jobs/{job_id}/artifact", status_code=204)
async def delete_project_build_artifact(
    project_id: int,
    job_id: int,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    """删除指定构建任务的归档产物，但保留任务历史。"""

    await ProjectService(session).get(project_id, user_id=current.user.id)
    await ProjectBuildService(session).delete_artifact(project_id=project_id, job_id=job_id)
    return Response(status_code=204)


@router.post("/projects/{project_id}/build-jobs/{job_id}/access", response_model=ProjectBuildJobAccessResponse)
async def create_project_build_job_access(
    project_id: int,
    job_id: int,
    current: Annotated[AuthContext, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProjectBuildJobAccessResponse:
    """为当前登录用户签发私有构建产物浏览的短期访问授权。"""

    import time
    from datetime import datetime, timezone
    from app.core.config import get_settings
    from app.services.token_service import TokenService

    service = ProjectBuildService(session)
    job = await service.get_job_by_project_and_id(project_id, job_id)
    project = await ProjectService(session).get(job.project_id, user_id=current.user.id)
    if not job.artifact_storage_key:
        raise AppException(
            status_code=404,
            code="BUILD_ARTIFACT_NOT_FOUND",
            detail="当前构建任务尚未生成可浏览产物。",
            headers={"Cache-Control": "no-store"},
        )

    expires_in = 300
    token = TokenService.generate_build_access_token(
        workspace_grant=await ticket_grant(session, project.workspace_id),
        project_id=project_id,
        job_id=job_id,
        user_id=current.user.id,
        expires_in_seconds=expires_in,
    )
    expires_at = datetime.fromtimestamp(time.time() + expires_in, tz=timezone.utc).isoformat()
    settings = get_settings()
    from app.services.preview_origin_service import isolated_preview_origin
    public_base = isolated_preview_origin()
    browse_url = f"{public_base}/build-artifacts/{project_id}/{job_id}/?token={token}"

    return ProjectBuildJobAccessResponse(
        browse_url=browse_url,
        token=token,
        expires_at=expires_at,
        expires_in_seconds=expires_in,
    )
