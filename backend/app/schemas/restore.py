"""文件功能：声明单进程管理员恢复会话、分片和恢复确认的脱敏契约。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

from .backup import BackupKeyRequest, BackupSnapshot


class RestoreSource(BaseModel):
    """只能选择本仓恢复点或指定大小的外部文件，禁止客户端指定目录。"""

    model_config = ConfigDict(extra="forbid")
    snapshot_id: str | None = Field(None, pattern="^[0-9a-f]{32}$")
    size: int | None = Field(None, gt=0)

    @model_validator(mode="after")
    def one_source(self):
        """来源必须唯一。"""
        if bool(self.snapshot_id) == bool(self.size):
            raise ValueError("请指定一种恢复来源。")
        return self


class RestoreKey(BaseModel):
    """上传包的密钥只在内存中保留到副本生成。"""

    model_config = ConfigDict(extra="forbid")
    key: SecretStr | None = None


class RestoreConfirmation(BackupKeyRequest):
    """预检标识绑定本次选定的备份和目标。"""

    confirmation: str


class RestoreExecution(RestoreConfirmation):
    """仅在生成副本前接受明确选择，后续启用不得变更目标。"""

    use_historical: bool = False


class RestoreStatus(BaseModel):
    """阶段独立于仓库和业务库，供页面刷新后查询。"""

    id: str
    state: Literal[
        "uploading",
        "selected",
        "checking",
        "checked",
        "restoring",
        "ready",
        "activating",
        "failed",
        "cancelled",
        "activated",
        "rolled_back",
    ]
    size: int
    received: int = 0
    part_size: int = 8 * 1024 * 1024
    phase: str = ""
    completed: int = 0
    total: int = 0
    message: str = ""
    snapshot: BackupSnapshot | None = None
    confirmation: str = ""
    expires_at: datetime
    can_activate: bool = False
    storage_target: str = ""
    historical_target: str = ""
    use_historical: bool = False
    required_bytes: int = 0
    free_bytes: int = 0
