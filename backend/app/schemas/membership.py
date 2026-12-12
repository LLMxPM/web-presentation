"""文件功能：定义空间邀请、治理命令、成员目录和审计的最小对外字段。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import SchemaBase

AssignableRole = Literal["member", "viewer"]


class Command(BaseModel):
    """不允许客户端指定操作者或其他隐含授权字段。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TargetQuery(Command):
    username: str = Field(min_length=1, max_length=64)


class InvitationCreate(TargetQuery):
    expected_user_id: int = Field(gt=0)
    role: AssignableRole


class RoleChange(Command):
    expected_revision: int = Field(gt=0)
    role: AssignableRole


class Transfer(Command):
    target_user_id: int = Field(gt=0)
    owner_revision: int = Field(gt=0)
    target_revision: int = Field(gt=0)


class Recovery(Transfer):
    owner_user_id: int = Field(gt=0)
    reason: str = Field(min_length=1, max_length=500)


class Person(SchemaBase):
    user_id: int
    username: str
    display_name: str


class MemberItem(Person):
    role: str
    revision: int
    joined_at: datetime | None
    enabled: bool | None = None


class InvitationItem(SchemaBase):
    id: str
    workspace_id: int
    workspace_name: str
    workspace_code: str
    sender: Person
    recipient: Person
    role: AssignableRole
    status: str
    expires_at: datetime


class EventItem(SchemaBase):
    id: int
    action: str
    actor_id: int
    target_id: int | None
    before_role: str | None
    after_role: str | None
    reason: str | None
    created_at: datetime


class RecoveryItem(SchemaBase):
    workspace_id: int
    name: str
    owner_revision: int
    candidates: list[MemberItem]
