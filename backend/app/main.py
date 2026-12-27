"""文件功能：定义 FastAPI 应用入口、生命周期和全局异常处理。"""

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager, suppress
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.ai.background_run_manager import AgentBackgroundRunManager
from app.ai.component_mutation_queue import (
    recover_interrupted_component_mutation_tasks,
    run_ai_component_mutation_queue_loop,
)
from app.ai.external_task_queue import run_ai_external_task_coordinator
from app.ai.image_generation_queue import (
    recover_interrupted_image_generation_jobs_on_startup,
    run_ai_image_generation_queue_loop,
)
from app.ai.page_mutation_queue import (
    recover_interrupted_ai_page_mutation_jobs_on_startup,
    run_ai_page_mutation_queue_loop,
)
from app.ai.process_liveness import ensure_agent_process_owner
from app.ai.process_reaper import run_agent_process_monitor
from app.ai.registry import AgentRegistry
from app.ai.run_recovery import recover_interrupted_agent_runs_on_startup
from app.api.external_openapi import install_external_operation_openapi
from app.api.router import api_router
from app.api.routes import (
    build_artifacts,
    internal_runtime,
    preview,
    runtime_configs,
    well_known,
)
from app.core.config import get_settings, validate_runtime_role_targets
from app.core.exceptions import AppException
from app.core.logging_config import (
    bind_request_id,
    configure_app_logging,
    reset_request_id,
    sanitize_log_text,
)
from app.db import metrics as write_path_metrics
from app.db.errors import (
    DatabaseConnectivityError,
    format_database_connectivity_error,
    is_database_connectivity_error,
    is_pool_timeout,
)
from app.db.profile import resolve_deployment_profile
from app.db.session import get_session_factory, pool_timeout_log_fields
from app.db.sqlite_single_process import (
    SqliteSingleProcessGuard,
    ensure_sqlite_single_process,
)
from app.services.ai_model_catalog_service import (
    AiModelCatalogService,
    run_model_catalog_sync_loop,
)
from app.services.asset_binding_service import run_asset_binding_expiry_loop
from app.services.asset_render_hint_backfill_job_service import (
    recover_interrupted_asset_render_hint_backfill_jobs_on_startup,
    run_asset_render_hint_backfill_queue_loop,
)
from app.services.backups.lite import start_when_active
from app.services.backups.manager import BackupManager
from app.services.bootstrap_service import BootstrapService
from app.services.mutation_job_service import (
    run_api_mutation_sweeper_loop,
    run_api_mutation_worker_loop,
)
from app.services.page_screenshot_job_service import (
    recover_interrupted_screenshot_jobs_on_startup,
    run_page_screenshot_queue_loop,
)
from app.services.page_screenshot_queue_worker import drain_page_screenshot_jobs
from app.services.project_build_service import (
    recover_interrupted_build_jobs_on_startup,
    run_project_build_queue_loop,
)
from app.services.redis_runtime_client import (
    ensure_redis_runtime_available,
    resolve_runtime_state_profile,
    validate_runtime_state_deployment,
)
from app.services.rendering.coordinator import get_render_coordinator
from app.services.runtime_artifact_store import (
    RuntimeArtifactStore,
    run_runtime_artifact_sweeper,
)
from app.services.signing_identity import validate_shared_identity_deployment
from app.services.system_settings_service import (
    load_system_settings_on_startup,
    run_system_settings_version_sync_loop,
)

logger = logging.getLogger(__name__)
access_logger = logging.getLogger("app.access")
_SKIPPED_ACCESS_LOG_PATHS = frozenset({"/healthz"})
_QUIET_ACCESS_LOG_PATHS = frozenset(
    {
        "/readyz",
        "/.well-known/jwks.json",
        "/internal/runtime/build-jobs/claim",
    }
)
_QUIET_ACCESS_LOG_SLOW_THRESHOLD_MS = 1000.0


def _resolve_access_log_level(path: str, status_code: int, duration_ms: float) -> int | None:
    """判定当前请求应使用的访问日志等级。

    探活 `/healthz` 完全跳过；高频内部轮询与探活在正常且快速响应时降级为 DEBUG，
    异常状态码或慢请求仍保留 INFO 以便排障。
    """

    if path in _SKIPPED_ACCESS_LOG_PATHS:
        return None
    if (
        path in _QUIET_ACCESS_LOG_PATHS
        and status_code < 400
        and duration_ms < _QUIET_ACCESS_LOG_SLOW_THRESHOLD_MS
    ):
        return logging.DEBUG
    return logging.INFO


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动时校验数据库、Redis 运行态并初始化默认管理员。"""

    page_screenshot_queue_task: asyncio.Task[None] | None = None
    asset_render_hint_backfill_queue_task: asyncio.Task[None] | None = None
    runtime_artifact_sweeper_task: asyncio.Task[None] | None = None
    ai_page_mutation_queue_task: asyncio.Task[None] | None = None
    ai_image_generation_queue_task: asyncio.Task[None] | None = None
    ai_external_task_coordinator_task: asyncio.Task[None] | None = None
    ai_component_mutation_queue_task: asyncio.Task[None] | None = None
    model_catalog_sync_task: asyncio.Task[None] | None = None
    system_settings_sync_task: asyncio.Task[None] | None = None
    ai_process_monitor_task: asyncio.Task[None] | None = None
    api_mutation_worker_task: asyncio.Task[None] | None = None
    api_mutation_sweeper_task: asyncio.Task[None] | None = None
    asset_binding_expiry_task: asyncio.Task[None] | None = None
    project_build_queue_task: asyncio.Task[None] | None = None
    render_coordinator_task: asyncio.Task[None] | None = None
    render_coordinator = get_render_coordinator()
    agent_background_run_manager: AgentBackgroundRunManager = app.state.agent_background_run_manager
    sqlite_single_process_guard: SqliteSingleProcessGuard | None = None
    try:
        # SQLite 文件库必须单进程写入；多 worker / 共享数据卷直接拒绝启动。
        # 必须在任何数据库访问之前取得，否则并发写入会绕过单写者边界。
        sqlite_single_process_guard = ensure_sqlite_single_process(get_settings().database_url)
        app.state.sqlite_single_process_guard = sqlite_single_process_guard
        session_factory = get_session_factory()
        await BootstrapService(session_factory).ensure_default_admin()
        async with session_factory() as catalog_session:
            await AiModelCatalogService(catalog_session).ensure_minimal_catalog()
        async with session_factory() as startup_session:
            await load_system_settings_on_startup(startup_session)
        validate_runtime_state_deployment(get_settings())
        validate_runtime_role_targets(get_settings())
        validate_shared_identity_deployment(get_settings())
        ensure_redis_runtime_available()
        _log_runtime_state_startup(app)
        async with session_factory() as owner_session:
            await ensure_agent_process_owner(owner_session)
            await owner_session.commit()
        await recover_interrupted_agent_runs_on_startup(session_factory)
        ai_process_monitor_task = start_when_active(
            run_agent_process_monitor(session_factory, agent_background_run_manager),
            name="ai-process-monitor",
        )
        await recover_interrupted_build_jobs_on_startup(session_factory)
        await recover_interrupted_screenshot_jobs_on_startup(session_factory)
        await recover_interrupted_asset_render_hint_backfill_jobs_on_startup(session_factory)
        await recover_interrupted_ai_page_mutation_jobs_on_startup(session_factory)
        await recover_interrupted_image_generation_jobs_on_startup(session_factory)
        await recover_interrupted_component_mutation_tasks(session_factory)
        # 远程渲染控制面：Backend 不再启动本地 Chromium，由 RenderCoordinator
        # 通过受信 Renderer Worker API 完成调度、重试与结果落库。
        page_screenshot_queue_task = _start_page_screenshot_queue_task()
        render_coordinator_task = start_when_active(
            render_coordinator.run_forever(),
            name="render-coordinator",
        )
        asset_render_hint_backfill_queue_task = _start_asset_render_hint_backfill_queue_task()
        runtime_artifact_sweeper_task = start_when_active(
            run_runtime_artifact_sweeper(),
            name="runtime-artifact-sweeper",
        )
        asset_binding_expiry_task = start_when_active(
            run_asset_binding_expiry_loop(session_factory),
            name="asset-binding-expiry",
        )
        api_mutation_worker_task = start_when_active(
            run_api_mutation_worker_loop(session_factory),
            name="api-mutation-worker",
        )
        api_mutation_sweeper_task = start_when_active(
            run_api_mutation_sweeper_loop(session_factory),
            name="api-mutation-sweeper",
        )
        project_build_queue_task = start_when_active(
            run_project_build_queue_loop(session_factory),
            name="project-build-queue",
        )
        ai_page_mutation_queue_task = start_when_active(
            run_ai_page_mutation_queue_loop(session_factory),
            name="ai-page-mutation-queue",
        )
        ai_image_generation_queue_task = start_when_active(
            run_ai_image_generation_queue_loop(session_factory, app=app),
            name="ai-image-generation-queue",
        )
        ai_external_task_coordinator_task = start_when_active(
            run_ai_external_task_coordinator(session_factory, app=app),
            name="ai-external-task-coordinator",
        )
        ai_component_mutation_queue_task = start_when_active(
            run_ai_component_mutation_queue_loop(session_factory),
            name="ai-component-mutation-queue",
        )
        model_catalog_sync_task = start_when_active(
            run_model_catalog_sync_loop(session_factory),
            name="ai-model-catalog-sync",
        )
        system_settings_sync_task = start_when_active(
            run_system_settings_version_sync_loop(session_factory),
            name="system-settings-sync",
        )
    except SQLAlchemyError as exc:
        if is_database_connectivity_error(exc):
            _raise_database_connectivity_error(exc, phase="Backend 启动时")
        raise
    backup_schedule = start_when_active(app.state.backups.scheduler(), name="backup-scheduler")
    try:
        yield
    finally:
        await _stop_background_task(backup_schedule)
        await app.state.backups.shutdown()
        await agent_background_run_manager.shutdown()
        if ai_process_monitor_task is not None:
            await _stop_background_task(ai_process_monitor_task)
        if page_screenshot_queue_task is not None:
            await _stop_background_task(page_screenshot_queue_task)
        if render_coordinator_task is not None:
            await _stop_background_task(render_coordinator_task)
        # 请求内“提交并等待”的兼容路径也会登记真实执行任务；渲染链路由
        # 协调器与 Renderer 负责回收，这里只等待领域任务安全收敛。
        await drain_page_screenshot_jobs()
        if asset_render_hint_backfill_queue_task is not None:
            await _stop_background_task(asset_render_hint_backfill_queue_task)
        if runtime_artifact_sweeper_task is not None:
            await _stop_background_task(runtime_artifact_sweeper_task)
        if asset_binding_expiry_task is not None:
            await _stop_background_task(asset_binding_expiry_task)
        if api_mutation_worker_task is not None:
            await _stop_background_task(api_mutation_worker_task)
        if api_mutation_sweeper_task is not None:
            await _stop_background_task(api_mutation_sweeper_task)
        if project_build_queue_task is not None:
            await _stop_background_task(project_build_queue_task)
        if ai_page_mutation_queue_task is not None:
            await _stop_background_task(ai_page_mutation_queue_task)
        if ai_image_generation_queue_task is not None:
            await _stop_background_task(ai_image_generation_queue_task)
        if ai_external_task_coordinator_task is not None:
            await _stop_background_task(ai_external_task_coordinator_task)
        if ai_component_mutation_queue_task is not None:
            await _stop_background_task(ai_component_mutation_queue_task)
        if model_catalog_sync_task is not None:
            await _stop_background_task(model_catalog_sync_task)
        if system_settings_sync_task is not None:
            await _stop_background_task(system_settings_sync_task)
        # 所有后台写入任务都已停止，最后才释放单进程写锁。
        if sqlite_single_process_guard is not None:
            sqlite_single_process_guard.release()
            app.state.sqlite_single_process_guard = None


def create_app() -> FastAPI:
    """创建应用实例并注册路由与异常处理。"""

    settings = get_settings()
    configure_app_logging(settings)
    if settings.ai_test_mode == "mock":
        # mock 模式全局禁止真实模型网络请求；未被测试分派接管的
        # 模型调用会立即失败，FunctionModel 不受影响。
        from app.ai.testing.dispatch import enforce_mock_model_request_fence

        enforce_mock_model_request_fence()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.state.agent_background_run_manager = AgentBackgroundRunManager()
    app.state.backups = BackupManager()
    app.middleware("http")(app.state.backups.window.middleware)
    # 单进程守卫在 lifespan 中获取：本模块底部有模块级 create_app()，
    # 在导入期抢文件锁会让任何 import app 的脚本/测试都可能失败。
    app.state.sqlite_single_process_guard = None
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router, prefix="/api")
    from app.api.business_origin import enforce_business_origin
    app.middleware("http")(enforce_business_origin)
    app.include_router(runtime_configs.router, tags=["runtime-configs"])
    app.include_router(build_artifacts.router, tags=["build-artifacts"])
    app.include_router(preview.router_public, tags=["preview"])
    app.include_router(internal_runtime.router, tags=["internal-runtime"])
    app.include_router(well_known.router, tags=["well-known"])
    install_external_operation_openapi(app)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> JSONResponse:
        """返回容器存活状态；不触发数据库和外部服务探测。"""

        return JSONResponse({"status": "ok"})

    @app.get("/readyz", include_in_schema=False)
    async def readyz() -> JSONResponse:
        """就绪探针：数据库可连通、渲染 Worker 已配置；不替代 /healthz 存活语义。

        不探测 Renderer 存活：外部服务抖动不应把 Backend 打成 not_ready。
        """

        checks: dict[str, Any] = {}

        try:
            async with get_session_factory()() as session:
                await session.execute(text("SELECT 1"))
            checks["database_reachable"] = True
        except Exception as exc:  # noqa: BLE001
            checks["database_reachable"] = False
            checks["database_error"] = type(exc).__name__

        checks["render_workers_configured"] = bool(settings.render_workers_config)
        checks["sqlite_single_process"] = app.state.sqlite_single_process_guard is not None
        # 静态部署画像：只反映配置派生结果，不做连接探测。
        deployment_profile = resolve_deployment_profile(settings)
        checks["deployment_profile"] = deployment_profile.name
        checks["backend_multi_process_allowed"] = deployment_profile.backend_multi_process_allowed
        # 静态元数据：只报告后端类型与临时性，不做连接探测，避免瞬断触发容器重启。
        runtime_state_backend, runtime_state_ephemeral = resolve_runtime_state_profile(settings.redis_url)
        checks["runtime_state_backend"] = runtime_state_backend
        checks["runtime_state_ephemeral"] = runtime_state_ephemeral

        ready = checks["database_reachable"] and checks["render_workers_configured"]
        return JSONResponse(
            {"status": "ready" if ready else "not_ready", "checks": checks},
            status_code=200 if ready else 503,
        )

    @app.get("/metrics/db-write", include_in_schema=False)
    async def db_write_metrics() -> JSONResponse:
        """导出进程内 SQLite 写路径打点快照，供基线采集；默认关闭时仍返回 enabled=false。"""

        return JSONResponse(write_path_metrics.snapshot())

    @app.get("/metrics/job-queues", include_in_schema=False)
    async def job_queue_metrics() -> JSONResponse:
        """导出持久化队列积压与租约年龄，供容量基线与积压告警使用。"""

        from app.services.job_queue_metrics import snapshot_job_queue_metrics

        async with get_session_factory()() as session:
            payload = await snapshot_job_queue_metrics(session)
        return JSONResponse(payload)

    @app.get("/metrics/runtime-state", include_in_schema=False)
    async def runtime_state_metrics() -> JSONResponse:
        """导出运行态后端聚合指标，供容量基线与排障使用。

        只返回后端类型与聚合计数/字节，不返回 key 名称、payload 内容或连接串。
        """

        store = RuntimeArtifactStore()
        stats = store.runtime.stats()
        return JSONResponse(stats.as_dict())

    _mount_ai_runtime(app)

    @app.middleware("http")
    async def bind_request_context(request: Request, call_next):
        """为每个请求绑定 request_id，并输出安全访问日志。"""

        request_id = _resolve_request_id(request)
        token = bind_request_id(request_id)
        start_time = time.perf_counter()
        request.state.request_started_at = start_time
        path = request.url.path
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            logger.exception(
                "Backend 请求出现未处理异常。",
                extra={
                    "event": "http.request.failed",
                    "request_id": request_id,
                    "method": request.method,
                    "path": path,
                    "status_code": 500,
                    "duration_ms": duration_ms,
                },
            )
            reset_request_id(token)
            raise

        response.headers["X-Request-ID"] = request_id
        if settings.access_log_enabled:
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            access_level = _resolve_access_log_level(path, response.status_code, duration_ms)
            if access_level is not None and access_logger.isEnabledFor(access_level):
                access_logger.log(
                    access_level,
                    "Backend 请求完成。",
                    extra={
                        "event": "http.request.completed",
                        "request_id": request_id,
                        "method": request.method,
                        "path": path,
                        "status_code": response.status_code,
                        "duration_ms": duration_ms,
                        "client_ip": request.client.host if request.client else "",
                    },
                )
        reset_request_id(token)
        return response

    @app.exception_handler(AppException)
    async def handle_app_exception(_: Request, exc: AppException) -> JSONResponse:
        content = {"code": exc.code, "message": exc.detail}
        if exc.data is not None:
            content["data"] = exc.data
        return JSONResponse(
            status_code=exc.status_code,
            content=content,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation_exception(request: Request, exc: RequestValidationError) -> JSONResponse:
        validation_errors = _sanitize_validation_errors(exc.errors())
        if request.url.path.startswith("/api/admin/backups/"):
            # 恢复确认缺字段时，Pydantic 的 input 可能包含整份密码或密钥请求。
            for error in validation_errors:
                error.pop("input", None)
        first_error = validation_errors[0] if validation_errors else {}
        message = _format_request_validation_message(first_error)
        return JSONResponse(
            status_code=422,
            content={
                "code": "VALIDATION_ERROR",
                "message": message,
                "detail": validation_errors,
            },
        )

    @app.exception_handler(SQLAlchemyError)
    async def handle_sqlalchemy_exception(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        """保持 503 响应契约，池耗尽时仅记录路由模板，不输出实际参数和票据。"""

        if is_database_connectivity_error(exc):
            message = format_database_connectivity_error(exc, settings.database_url, phase="Backend 请求时")
            extra = {}
            if is_pool_timeout(exc):
                # 嵌套路由的原始 path 可能不含 /api 或 /api/v1 前缀。
                route = request.scope.get("fastapi", {}).get("effective_route_context") or request.scope.get("route")
                extra = {
                    **pool_timeout_log_fields(),
                    "event": "db.pool.timeout",
                    "method": request.method,
                    "path": getattr(route, "path", "<unknown>"),
                    "status_code": 503,
                    "duration_ms": round((time.perf_counter() - request.state.request_started_at) * 1000, 2),
                }
            logger.error("%s", message, extra=extra)
            return JSONResponse(
                status_code=503,
                content={"code": "DATABASE_UNAVAILABLE", "message": "数据库连接不可用，请稍后重试。"},
            )
        raise exc

    return app


def _format_request_validation_message(error: dict) -> str:
    """将 FastAPI 参数校验错误转换为面向前端用户的中文提示。"""

    loc = error.get("loc")
    field_path = ".".join(str(item) for item in loc if item not in {"body", "query", "path"}) if isinstance(loc, (list, tuple)) else ""
    raw_message = str(error.get("msg") or "").strip()
    if field_path and raw_message:
        return f"请求参数 {field_path} 不符合要求：{raw_message}"
    if field_path:
        return f"请求参数 {field_path} 不符合要求。"
    return "请求参数不符合要求，请检查后再提交。"


def _sanitize_validation_errors(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """清洗 FastAPI 校验错误，确保 detail 可被 JSONResponse 序列化。"""

    return [_sanitize_jsonable(error) for error in errors]


def _sanitize_jsonable(value: Any) -> Any:
    """递归转换异常等非 JSON 友好对象，保留校验错误的结构化字段。"""

    if isinstance(value, dict):
        return {str(key): _sanitize_jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_sanitize_jsonable(item) for item in value]
    if isinstance(value, tuple):
        return [_sanitize_jsonable(item) for item in value]
    if isinstance(value, Exception):
        return str(value)
    return value


def _mount_ai_runtime(app: FastAPI) -> None:
    """把动态 Agent 注册表挂载到当前 FastAPI 应用，具体调用由路由依赖守卫动态判定。"""

    app.state.ai_registry = AgentRegistry()


def _start_page_screenshot_queue_task() -> asyncio.Task[None]:
    """启动页面截图队列后台任务。"""

    return start_when_active(
        run_page_screenshot_queue_loop(get_session_factory()),
        name="page-screenshot-queue",
    )


def _start_asset_render_hint_backfill_queue_task() -> asyncio.Task[None]:
    """启动资源比例回填队列后台任务。"""

    return start_when_active(
        run_asset_render_hint_backfill_queue_loop(get_session_factory()),
        name="asset-render-hint-backfill-queue",
    )


async def _stop_background_task(task: asyncio.Task[None]) -> None:
    """取消后台任务并等待退出，避免应用关闭时遗留清理协程。"""

    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


def _log_runtime_state_startup(app: FastAPI) -> None:
    """记录运行态后端类型、临时性、进程边界与清扫周期，不输出 URL 或 key 内容。"""

    settings = get_settings()
    backend_kind, ephemeral = resolve_runtime_state_profile(settings.redis_url)
    logger.info(
        "运行态存储后端已就绪。",
        extra={
            "event": "runtime_state.startup",
            "runtime_state_backend": backend_kind,
            "runtime_state_ephemeral": ephemeral,
            "runtime_state_sweep_interval_seconds": round(
                float(settings.runtime_artifact_sweep_interval_seconds), 3
            )
            if ephemeral
            else None,
            "sqlite_single_process": app.state.sqlite_single_process_guard is not None,
            "deployment_profile": resolve_deployment_profile(settings).name,
        },
    )


def _raise_database_connectivity_error(exc: SQLAlchemyError, *, phase: str) -> None:
    """将底层连库异常压缩为一条安全日志，并阻止原始调用栈继续向外展示。"""

    message = format_database_connectivity_error(exc, get_settings().database_url, phase=phase)
    logger.error("%s", message)
    raise DatabaseConnectivityError(message) from None


def _resolve_request_id(request: Request) -> str:
    """优先使用上游请求 ID；缺失或非法时生成短 ID。"""

    raw_request_id = request.headers.get("x-request-id") or ""
    normalized = "".join(ch for ch in sanitize_log_text(raw_request_id, max_length=128) if ch.isalnum() or ch in "-_.")
    if normalized:
        return normalized[:128]
    return f"req-{uuid.uuid4().hex[:16]}"


app = create_app()


def main() -> None:
    """使用当前配置启动开发服务器。"""

    settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=settings.app_reload,
        access_log=False,
        log_config=None,
    )
