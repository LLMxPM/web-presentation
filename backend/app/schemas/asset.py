"""文件功能：定义静态资源序列化协议模型，覆盖资源元数据、内容编辑与归档交互。"""

from datetime import datetime

from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, computed_field, model_serializer, model_validator

from app.models.enums import AssetRole, AssetType, RecordStatus
from app.schemas.common import SchemaBase
from app.services.asset_render_metadata_service import AssetRenderMetadataService


FOUNDATION_ASSET_TYPES = {AssetType.ICON, AssetType.FONT}


def resolve_asset_role(asset_type: AssetType | str) -> AssetRole:
    """根据资源类型推导平台职责分组。"""

    resolved_type = asset_type if isinstance(asset_type, AssetType) else AssetType(str(asset_type))
    return AssetRole.FOUNDATION if resolved_type in FOUNDATION_ASSET_TYPES else AssetRole.CONTENT


class AssetFontConfigSummary(BaseModel):
    revision: int = 1
    """资产列表中携带的字体配置摘要。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: int
    asset_name: str
    font_family: str
    font_format: str
    font_weight: str
    font_style: str
    font_display: str
    status: RecordStatus


class AssetIconAnalysisPayload(BaseModel):
    """图标资产分析结果的结构化载荷。"""

    format: Literal["svg", "image", "unknown"] = "unknown"
    render_mode: Literal["inline_svg", "image"] = "image"
    style: Literal["stroke", "fill", "mixed", "complex", "unknown"] = "unknown"
    inline_safe: bool = False
    stroke_width_editable: bool = False
    analysis_status: Literal["analyzed", "unsupported", "error"] = "unsupported"
    reasons: list[str] = Field(default_factory=list)


class AssetModel3dCameraSummary(BaseModel):
    """三维资源内可静态读取的相机摘要；索引为源文件身份，名称仅作辅助。"""

    index: int = Field(ge=0)
    name: str | None = None
    type: Literal["perspective", "orthographic"] = "perspective"


class AssetModel3dAnimationSummary(BaseModel):
    """三维资源内动作摘要；supported=false 时不得作为可执行动作推荐。"""

    index: int = Field(ge=0)
    name: str | None = None
    channel_count: int = Field(default=0, ge=0)
    duration_ms: int = Field(default=0, ge=0)
    target_paths: list[str] = Field(default_factory=list)
    supported: bool = False
    unsupported_reasons: list[str] = Field(default_factory=list)
    signature: str = ""


class AssetModel3dAnalysisPayload(BaseModel):
    """三维资源（model3d）静态分析结果的结构化载荷。"""

    format: Literal["glb", "gltf"] = "glb"
    gltf_version: str = "2.0"
    scene_count: int = Field(default=0, ge=0)
    default_scene_index: int | None = Field(default=None, ge=0)
    cameras: list[AssetModel3dCameraSummary] = Field(default_factory=list)
    animations: list[AssetModel3dAnimationSummary] = Field(default_factory=list)
    # 旧记录缺省为 0：资源详情仍可读，但动作按未分析处理，不宣称可执行。
    animation_analysis_version: int = Field(default=0, ge=0)
    extensions_used: list[str] = Field(default_factory=list)
    extensions_required: list[str] = Field(default_factory=list)
    validation_profile: str = "model3d-glb-v2"
    warnings: list[str] = Field(default_factory=list)


class AssetAnalysisMetadata(BaseModel):
    """资产机器分析结构化元数据；按 kind 选择 icon 或 model3d 载荷。"""

    schema_version: int = 1
    kind: Literal["icon", "model3d"] = "icon"
    icon: AssetIconAnalysisPayload | None = None
    model3d: AssetModel3dAnalysisPayload | None = None

    @model_validator(mode="after")
    def validate_kind_payload(self) -> "AssetAnalysisMetadata":
        """校验 kind 与实际载荷一致，避免出现半截分析摘要。"""

        if self.kind == "icon" and self.icon is None:
            raise ValueError("icon 分析元数据缺少 icon 载荷。")
        if self.kind == "model3d" and self.model3d is None:
            raise ValueError("model3d 分析元数据缺少 model3d 载荷。")
        return self

    @model_serializer(mode="wrap")
    def serialize_active_payload(self, handler):
        """序列化时只保留与 kind 对应的载荷，不输出另一分支的 null 键。"""

        data = handler(self)
        return {
            key: value
            for key, value in data.items()
            if not (key in {"icon", "model3d"} and value is None)
        }


class AssetResponse(BaseModel):
    """公开静态资源返回模型。"""

    revision: int = 1

    model_config = ConfigDict(from_attributes=True)

    id: int
    workspace_id: int
    name: str
    file_name: str
    original_name: str
    description: str | None = None
    file_size: int
    file_hash: str
    content_type: str | None = None
    asset_type: AssetType
    asset_role: AssetRole = AssetRole.CONTENT
    render_type: AssetType = AssetType.IMAGE
    tags: list[str] = Field(default_factory=list)
    analysis_metadata: AssetAnalysisMetadata | None = None
    render_metadata: dict | None = None
    approx_aspect_ratio: str | None = None
    approx_aspect_ratio_value: float | None = None
    aspect_ratio_source: str | None = None
    status: RecordStatus = RecordStatus.ACTIVE
    archived_at: datetime | None = None
    archive_reason: str | None = None
    source_asset_id: int | None = None
    history_kind: str | None = None
    content_editable: bool = False
    url: str | None = None
    font_config: AssetFontConfigSummary | None = None
    rename_block_reason: str | None = None
    delete_block_reason: str | None = None
    archive_block_reason: str | None = None
    archive_warning_reasons: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def fill_derived_asset_fields(self) -> "AssetResponse":
        """补齐由 asset_type 派生的角色、渲染类型与近似比例摘要。"""

        self.asset_role = resolve_asset_role(self.asset_type)
        self.render_type = self.asset_type
        ratio_summary = AssetRenderMetadataService.summarize_metadata(self.render_metadata)
        self.approx_aspect_ratio = ratio_summary["approx_aspect_ratio"]
        self.approx_aspect_ratio_value = ratio_summary["approx_aspect_ratio_value"]
        self.aspect_ratio_source = ratio_summary["aspect_ratio_source"]
        self.content_editable = resolve_asset_content_editable(
            self.asset_type,
            self.original_name,
            self.content_type,
        )
        return self


class AssetUpdateRequest(BaseModel):
    """更新静态资源（如改名或修改标签）。"""

    expected_revision: int | None = Field(default=None, ge=1)

    name: Optional[str] = None
    original_name: Optional[str] = None
    description: Optional[str] = None
    tags: Optional[list[str]] = None
    approx_aspect_ratio: Optional[str] = None


def resolve_asset_content_editable(
    asset_type: AssetType | str,
    original_name: str | None,
    content_type: str | None = None,
) -> bool:
    """判断资源是否允许作为文本内容被读取和写回。"""

    resolved_type = asset_type if isinstance(asset_type, AssetType) else AssetType(str(asset_type))
    if resolved_type in {AssetType.DRAWIO, AssetType.MERMAID, AssetType.CHART, AssetType.FORMULA}:
        return True
    if resolved_type not in {AssetType.ICON, AssetType.IMAGE}:
        return False
    normalized_name = str(original_name or "").strip().lower()
    normalized_content_type = str(content_type or "").split(";", 1)[0].strip().lower()
    return normalized_name.endswith(".svg") or normalized_content_type == "image/svg+xml"


class AssetContentCreateRequest(BaseModel):
    """通过文本内容创建可编辑资源的请求体。"""

    asset_type: AssetType
    name: str = Field(min_length=1, max_length=255)
    original_name: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)
    description: str | None = None
    tags: list[str] = Field(default_factory=list)
    approx_aspect_ratio: str | None = None


class AssetContentUpdateRequest(BaseModel):
    """替换可编辑资源内容的请求体。"""

    expected_revision: int | None = Field(default=None, ge=1)

    content: str = Field(min_length=1)
    change_note: str | None = Field(default=None, max_length=255)


class AssetContentResponse(BaseModel):
    """返回可编辑资源的文本内容。"""

    asset: AssetResponse
    content: str


class AssetContentPreviewRequest(BaseModel):
    """预览资源内容改动的请求体。"""

    content: str = Field(min_length=1)


class AssetContentPreviewResponse(BaseModel):
    """资源内容改动预览结果。"""

    asset_id: int
    asset_name: str
    changed: bool
    unified_diff: str


class AssetCopyRequest(BaseModel):
    """复制资源记录的请求体。"""

    name: str | None = Field(default=None, max_length=255)
    original_name: str | None = Field(default=None, max_length=255)
    description: str | None = None
    tags: list[str] | None = None
    status: RecordStatus = RecordStatus.ACTIVE
    archive_reason: str | None = None


class AssetArchiveRequest(BaseModel):
    """归档资源的请求体。"""

    archive_reason: str | None = Field(default=None, max_length=1000)


class AssetRestoreRequest(BaseModel):
    """恢复归档资源的请求体。"""

    restore_reason: str | None = Field(default=None, max_length=1000)


class AssetBatchArchiveRequest(BaseModel):
    """批量归档资源的请求体。"""

    asset_ids: list[int] = Field(min_length=1, max_length=100)
    archive_reason: str | None = Field(default=None, max_length=1000)


class AssetBatchRestoreRequest(BaseModel):
    """批量恢复归档资源的请求体。"""

    asset_ids: list[int] = Field(min_length=1, max_length=100)
    restore_reason: str | None = Field(default=None, max_length=1000)


class AssetBatchDeleteRequest(BaseModel):
    """批量删除资源的请求体。"""

    asset_ids: list[int] = Field(min_length=1, max_length=100)


class AssetPackageExportRequest(BaseModel):
    """资源离线包导出的请求体。"""

    asset_ids: list[int] = Field(min_length=1, max_length=100)


class AssetDeleteBlockingReason(BaseModel):
    """描述阻止资源硬删除的单类引用或状态原因。"""

    code: str
    kind: str
    count: int = Field(default=1, ge=1)
    message: str


class AssetBatchOperationFailure(BaseModel):
    """批量资源操作中单个资源失败的明细。"""

    asset_id: int
    code: str
    detail: str
    blocking_reasons: list[AssetDeleteBlockingReason] = Field(default_factory=list)


class AssetBatchOperationResponse(BaseModel):
    """批量资源操作结果汇总，保留逐项失败原因。"""

    requested_count: int
    succeeded_count: int
    failed_count: int
    asset_ids: list[int] = Field(default_factory=list)
    failures: list[AssetBatchOperationFailure] = Field(default_factory=list)


class AssetPackageImportFailure(BaseModel):
    """资源离线包导入中单个资源失败的明细。"""

    name: str
    code: str
    detail: str


class AssetPackageImportItem(BaseModel):
    """资源离线包导入后单个资源的处理结果。"""

    name: str
    original_name: str
    asset_type: AssetType
    file_hash: str
    action: Literal["create", "update_metadata", "reuse"]
    asset_id: int | None = None


class AssetPackageImportResult(BaseModel):
    """资源离线包导入汇总结果。"""

    imported_count: int = 0
    updated_count: int = 0
    reused_count: int = 0
    failed_count: int = 0
    assets: list[AssetPackageImportItem] = Field(default_factory=list)
    failures: list[AssetPackageImportFailure] = Field(default_factory=list)


class AssetReferenceSummary(BaseModel):
    """描述资源当前被哪些业务对象引用。"""

    theme_count: int = 0
    font_count: int = 0
    page_count: int = 0
    component_count: int = 0
    component_version_count: int = 0
    project_audio_cue_count: int = 0
    project_build_extra_asset_count: int = 0
    active_binding_count: int = 0
    blocking_reasons: list[AssetDeleteBlockingReason] = Field(default_factory=list)
    references: list[dict[str, object]] = Field(default_factory=list)

    @computed_field
    @property
    def total_count(self) -> int:
        """统计全部业务引用与运行态持有数量之和。"""

        return (
            self.theme_count
            + self.font_count
            + self.page_count
            + self.component_count
            + self.component_version_count
            + self.project_audio_cue_count
            + self.project_build_extra_asset_count
            + self.active_binding_count
        )

    @computed_field
    @property
    def has_references(self) -> bool:
        """判断资源是否存在任意引用或运行态占用。"""

        return self.total_count > 0

    @computed_field
    @property
    def can_delete(self) -> bool:
        """判断当前资源是否满足立即硬删除的全部前置条件。"""

        return len(self.blocking_reasons) == 0


AssetRenderHintBackfillMode = Literal["preview", "apply"]
AssetRenderHintBackfillJobStatus = Literal["pending", "running", "succeeded", "failed", "skipped"]
AssetRenderHintBackfillJobGroupStatus = Literal["pending", "running", "succeeded", "failed", "partial"]


class AssetRenderHintBackfillJobCreateRequest(BaseModel):
    """创建资源渲染提示回填任务组请求。"""

    asset_types: list[Literal["image", "video", "drawio", "mermaid", "formula"]] | None = None
    asset_ids: list[int] | None = Field(default=None, max_length=500)
    mode: AssetRenderHintBackfillMode = "preview"
    overwrite_manual: bool = False


class AssetRenderHintBackfillFailure(BaseModel):
    """资源渲染提示回填失败明细。"""

    asset_id: int
    asset_name: str | None = None
    code: str
    detail: str


class AssetRenderHintBackfillJobResponse(SchemaBase):
    """资源渲染提示回填任务响应。"""

    id: int
    job_group_id: str | None
    workspace_id: int
    asset_id: int
    asset_name: str | None = None
    asset_type: AssetType
    source: str
    mode: AssetRenderHintBackfillMode
    overwrite_manual: bool
    status: AssetRenderHintBackfillJobStatus
    attempt_count: int
    current_render_metadata: dict | None = None
    next_render_metadata: dict | None = None
    current_approx_aspect_ratio: str | None = None
    next_approx_aspect_ratio: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_by: int | None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class AssetRenderHintBackfillJobGroupResponse(BaseModel):
    """资源渲染提示回填任务组聚合响应。"""

    job_group_id: str
    status: AssetRenderHintBackfillJobGroupStatus
    requested_count: int
    pending_count: int
    running_count: int
    succeeded_count: int
    failed_count: int
    skipped_count: int
    asset_ids: list[int] = Field(default_factory=list)
    jobs: list[AssetRenderHintBackfillJobResponse] = Field(default_factory=list)
    failures: list[AssetRenderHintBackfillFailure] = Field(default_factory=list)
