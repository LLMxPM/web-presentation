"""文件功能：定义平台备份策略、恢复点、任务进度与管理员接口契约。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

BackupMode = Literal["independent", "lightweight"]


class BackupKeyRequest(BaseModel):
    """敏感操作验证当前管理员密码，禁止记录明文。"""

    model_config = ConfigDict(extra="forbid")
    password: SecretStr


class BackupPolicy(BaseModel):
    """按平台时区每天执行，日、周、月保留集合取并集，手动快照独立保留。"""

    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool = False
    time: str = Field(default="03:00", pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
    daily: int = Field(default=7, ge=1, le=365)
    weekly: int = Field(default=4, ge=0, le=104)
    monthly: int = Field(default=6, ge=0, le=120)
    mode: BackupMode = "independent"
    screenshots: bool = False
    builds: bool = False


class BackupActivation(BaseModel):
    """确认已在仓库之外保存本次设置的密钥，成功后才提交策略。"""

    model_config = ConfigDict(extra="forbid", strict=True)
    setup_id: str = Field(pattern="^[0-9a-f]{32}$")
    key_saved: bool
    policy: BackupPolicy


class BackupSnapshot(BaseModel):
    """恢复点对外仅显示统计及兼容信息，不含对象路径或秘密。"""

    id: str = Field(pattern="^[0-9a-f]{32}$")
    created_at: datetime
    mode: BackupMode = "independent"
    automatic: bool
    database: Literal["sqlite", "postgresql"]
    revision: str
    version: str
    source: str
    screenshots: bool
    builds: bool
    count: int
    logical_bytes: int
    added_bytes: int
    database_bytes: int


class MissingRecord(BaseModel):
    """单次任务遇到的历史引用，不向管理端暴露文件地址。"""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["history", "attachment"]
    record_id: int = Field(gt=0)
    workspace_id: int
    digest: str = Field(pattern="^[0-9a-f]{64}$")


class AbandonMissing(BackupKeyRequest):
    """管理员确认指定失败任务中的单条历史引用。"""

    record: MissingRecord


class StorageRebind(BackupKeyRequest):
    """轻量回滚后的存储关联只接受已知驱动及 S3 字段，禁止任意宿主路径。"""

    driver: Literal["local", "s3"]
    endpoint: str = ""
    bucket: str = ""
    access_key: SecretStr = SecretStr("")
    secret_key: SecretStr = SecretStr("")
    region: str = ""


class BackupJob(BaseModel):
    """任务进度只报告脱敏后的错误，保留触发者供审计。"""

    id: str
    action: Literal["create", "verify", "delete", "export"]
    download_until: datetime | None = None
    mode: BackupMode | None = None
    missing: list[MissingRecord] = Field(default_factory=list)
    archive_bytes: int = 0
    snapshot_id: str
    operator: str
    status: Literal["running", "succeeded", "failed", "cancelled"] = "running"
    phase: str = "准备中"
    started_at: datetime
    finished_at: datetime | None = None
    total: int = 0
    completed: int = 0
    processed_bytes: int = 0
    bytes_per_second: int = 0
    remaining_seconds: int | None = None
    message: str = ""


class BackupOverview(BaseModel):
    """后台轮询视图，未启用时允许查看部署提示。"""

    available: bool
    state: Literal["not_initialized", "storage_unavailable", "key_pending", "key_mismatch", "ready", "unsupported"] = "ready"
    setup_id: str | None = None
    notice: str = ""
    timezone: str
    directory: str = ""
    free_bytes: int = 0
    used_bytes: int = 0
    next_run: datetime | None = None
    policy: BackupPolicy = Field(default_factory=BackupPolicy)
    snapshots: list[BackupSnapshot] = Field(default_factory=list)
    jobs: list[BackupJob] = Field(default_factory=list)
    maintenance: bool = False
    restore_result: Literal["activated", "rolled_back"] | None = None
    restore_id: str | None = None
    can_rebind: bool = False
    restore_session_id: str | None = None
