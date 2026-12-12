"""文件功能：验证工作空间静态资源描述字段的上传、列表、导入导出与更新行为。"""

import io
import json
import struct
import zipfile

from httpx import AsyncClient
import pytest
from sqlalchemy import select

from app.ai.image_history_hydration import reconcile_agent_image_asset_history
from app.core.time_utils import utc_now
from app.db.session import get_session_factory
from app.models.ai_agent_attachment import AiAgentImageAttachment
from app.models.asset import WorkspaceAsset
from app.models.asset_render_hint_backfill_job import AssetRenderHintBackfillJob
from app.models.user import User
from app.models.workspace_theme import WorkspaceTheme
from app.services.agent_image_attachment_service import AgentImageAttachmentService
from app.services.asset_service import AssetService
from app.services.project_artifact_builder import ProjectArtifactBuilder


def _build_png_header(width: int, height: int) -> bytes:
    """构造带尺寸信息的最小 PNG 头，供资源比例解析测试使用。"""

    return b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + struct.pack(">II", width, height)


async def _create_workspace(authenticated_client: AsyncClient, name: str) -> int:
    """创建测试工作空间并返回主键。"""

    response = await authenticated_client.post(
        "/api/workspaces",
        json={"name": name, "status": "active"},
    )
    assert response.status_code == 200
    return response.json()["id"]


async def test_asset_upload_should_default_description_to_null(
    authenticated_client: AsyncClient,
) -> None:
    """上传资源未传 description 时，应返回空描述。"""

    workspace_id = await _create_workspace(authenticated_client, "资源描述默认值空间")

    upload_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"fake-png", "image/png")},
        data={"asset_type": "image", "tags": "[]"},
    )
    assert upload_response.status_code == 200
    assert upload_response.json()["description"] is None
    assert upload_response.json()["asset_role"] == "content"
    assert upload_response.json()["render_type"] == "image"
    assert upload_response.json()["content_type"] == "image/png"


async def test_video_asset_upload_should_be_manageable_and_manifest_renderable(
    authenticated_client: AsyncClient,
    runtime_service_headers,
) -> None:
    """视频资源应支持上传、列表筛选，并在 artifact manifest 中输出 video 渲染类型。"""

    workspace_id = await _create_workspace(authenticated_client, "视频资源空间")

    upload_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("demo-video.mp4", b"fake-mp4-video", "video/mp4")},
        data={"asset_type": "video", "tags": '["演示"]', "name": "demo_video"},
    )
    assert upload_response.status_code == 200
    payload = upload_response.json()
    assert payload["asset_type"] == "video"
    assert payload["asset_role"] == "content"
    assert payload["render_type"] == "video"
    assert payload["content_type"] == "video/mp4"
    assert payload["content_editable"] is False

    list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"asset_type": "video"},
    )
    assert list_response.status_code == 200
    assert list_response.json()["items"][0]["name"] == "demo_video"

    async with get_session_factory()() as session:
        asset_mapping, asset_metadata = await ProjectArtifactBuilder(session).build_workspace_asset_snapshot(workspace_id)
    assert asset_mapping["demo_video"] == payload["file_hash"]
    assert asset_metadata["demo_video"]["render_type"] == "video"

    preview_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{payload['id']}/preview-artifact",
    )
    assert preview_response.status_code == 200
    artifact_id = preview_response.json()["artifact_id"]

    config_response = await authenticated_client.get(
        f"/internal/runtime/preview-artifacts/{artifact_id}/config-bundle",
        headers=runtime_service_headers(artifact_id),
    )
    assert config_response.status_code == 200
    asset_preview = config_response.json()["asset_preview"]
    assert asset_preview["name"] == "demo_video"
    assert asset_preview["render_type"] == "video"


async def test_asset_list_should_include_uploaded_description(
    authenticated_client: AsyncClient,
) -> None:
    """上传时传入的描述应能在列表接口中读回。"""

    workspace_id = await _create_workspace(authenticated_client, "资源描述列表空间")

    upload_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("poster.png", b"fake-poster", "image/png")},
        data={
            "asset_type": "image",
            "tags": "[]",
            "description": "首页海报插图",
        },
    )
    assert upload_response.status_code == 200
    assert upload_response.json()["description"] == "首页海报插图"

    list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"asset_type": "image"},
    )
    assert list_response.status_code == 200
    assert list_response.json()["items"][0]["description"] == "首页海报插图"


async def test_asset_list_should_page_keyword_and_tag_filter(
    authenticated_client: AsyncClient,
) -> None:
    """资源列表应按后端分页返回，并支持关键词和标签组合筛选。"""

    workspace_id = await _create_workspace(authenticated_client, "资源分页筛选空间")

    cases = [
        ("hero_alpha", "hero_alpha.svg", "首页 Hero 主视觉 A", ["封面"]),
        ("hero_beta", "hero_beta.svg", "首页 Hero 主视觉 B", ["封面"]),
        ("chart_delta", "chart_delta.svg", "数据图表", ["图表"]),
    ]
    for name, original_name, description, tags in cases:
        response = await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/assets/content",
            json={
                "asset_type": "image",
                "name": name,
                "original_name": original_name,
                "description": description,
                "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><rect width="16" height="16"/></svg>',
                "tags": tags,
            },
        )
        assert response.status_code == 200

    first_page_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={
            "keyword": "Hero",
            "tag": "封面",
            "page": 1,
            "page_size": 1,
            "sort_by": "name",
            "sort_order": "asc",
        },
    )
    assert first_page_response.status_code == 200
    first_page_payload = first_page_response.json()
    assert first_page_payload["total"] == 2
    assert first_page_payload["page"] == 1
    assert first_page_payload["page_size"] == 1
    assert [item["name"] for item in first_page_payload["items"]] == ["hero_alpha"]

    second_page_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={
            "keyword": "Hero",
            "tag": "封面",
            "page": 2,
            "page_size": 1,
            "sort_by": "name",
            "sort_order": "asc",
        },
    )
    assert second_page_response.status_code == 200
    assert [item["name"] for item in second_page_response.json()["items"]] == ["hero_beta"]


async def test_asset_tags_should_filter_by_asset_type(
    authenticated_client: AsyncClient,
) -> None:
    """标签汇总接口应按资源类型返回当前类型可用标签。"""

    workspace_id = await _create_workspace(authenticated_client, "资源标签类型筛选空间")
    cases = [
        ("icon", "brand_icon", "brand_icon.svg", ["品牌", "通用"]),
        ("image", "hero_image", "hero_image.svg", ["封面", "通用"]),
    ]
    for asset_type, name, original_name, tags in cases:
        response = await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/assets/content",
            json={
                "asset_type": asset_type,
                "name": name,
                "original_name": original_name,
                "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><rect width="16" height="16"/></svg>',
                "tags": tags,
            },
        )
        assert response.status_code == 200

    icon_tags_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets/tags",
        params={"asset_type": "icon"},
    )
    assert icon_tags_response.status_code == 200
    assert icon_tags_response.json() == ["品牌", "通用"]

    image_tags_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets/tags",
        params={"asset_type": "image"},
    )
    assert image_tags_response.status_code == 200
    assert image_tags_response.json() == ["封面", "通用"]


async def test_asset_list_and_tags_should_support_excluding_font_type(
    authenticated_client: AsyncClient,
) -> None:
    """资源管理页全部视图可通过排除字体类型读取非字体资源。"""

    workspace_id = await _create_workspace(authenticated_client, "资源排除字体空间")

    image_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"fake-png", "image/png")},
        data={"asset_type": "image", "tags": '["封面"]'},
    )
    assert image_response.status_code == 200

    font_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("brand.woff2", b"fake-font", "font/woff2")},
        data={"asset_type": "font", "tags": '["字体"]'},
    )
    assert font_response.status_code == 200

    list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"exclude_asset_type": "font"},
    )
    assert list_response.status_code == 200
    payload = list_response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["asset_type"] == "image"

    tags_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets/tags",
        params={"exclude_asset_type": "font"},
    )
    assert tags_response.status_code == 200
    assert tags_response.json() == ["封面"]


async def test_asset_tags_should_follow_asset_status_scope(
    authenticated_client: AsyncClient,
) -> None:
    """标签汇总与标签筛选应跟随资源状态范围，避免启用视图展示归档标签。"""

    workspace_id = await _create_workspace(authenticated_client, "资源标签状态范围空间")
    cases = [
        ("active_cover", ["启用标签"]),
        ("archived_cover", ["归档标签"]),
    ]
    created_assets: dict[str, dict] = {}
    for name, tags in cases:
        response = await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/assets/content",
            json={
                "asset_type": "image",
                "name": name,
                "original_name": f"{name}.svg",
                "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><rect width="16" height="16"/></svg>',
                "tags": tags,
            },
        )
        assert response.status_code == 200
        created_assets[name] = response.json()

    archive_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{created_assets['archived_cover']['id']}/archive",
        json={"archive_reason": "测试标签范围"},
    )
    assert archive_response.status_code == 200

    active_tags_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets/tags",
        params={"asset_type": "image"},
    )
    assert active_tags_response.status_code == 200
    assert active_tags_response.json() == ["启用标签"]

    archived_tags_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets/tags",
        params={"asset_type": "image", "status": "archived"},
    )
    assert archived_tags_response.status_code == 200
    assert archived_tags_response.json() == ["归档标签"]

    active_list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"asset_type": "image", "tag": "归档标签"},
    )
    assert active_list_response.status_code == 200
    assert active_list_response.json()["total"] == 0

    archived_list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"asset_type": "image", "status": "archived", "tag": "归档标签"},
    )
    assert archived_list_response.status_code == 200
    assert archived_list_response.json()["total"] == 1
    assert archived_list_response.json()["items"][0]["name"] == "archived_cover"


async def test_asset_update_should_persist_and_normalize_description(
    authenticated_client: AsyncClient,
) -> None:
    """更新资源描述时，应保存非空描述并把空白内容归一化为空值。"""

    workspace_id = await _create_workspace(authenticated_client, "资源描述更新空间")

    upload_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("logo.svg", b"<svg><path d='M0 0'/></svg>", "image/svg+xml")},
        data={"asset_type": "icon", "tags": "[]"},
    )
    assert upload_response.status_code == 200
    asset_id = upload_response.json()["id"]

    update_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{asset_id}",
        json={"description": "  品牌主 Logo，用于页眉与封面。  "},
    )
    assert update_response.status_code == 200
    assert update_response.json()["description"] == "品牌主 Logo，用于页眉与封面。"

    list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"asset_type": "icon"},
    )
    assert list_response.status_code == 200
    assert list_response.json()["items"][0]["description"] == "品牌主 Logo，用于页眉与封面。"

    clear_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{asset_id}",
        json={"description": "   "},
    )
    assert clear_response.status_code == 200
    assert clear_response.json()["description"] is None


async def test_asset_upload_should_reject_removed_illustration_type(
    authenticated_client: AsyncClient,
) -> None:
    """旧 illustration 类型已移除，上传时应直接被接口拒绝。"""

    workspace_id = await _create_workspace(authenticated_client, "旧插图类型拒绝空间")

    upload_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"fake-png", "image/png")},
        data={"asset_type": "illustration", "tags": "[]"},
    )

    assert upload_response.status_code == 422


async def test_asset_upload_same_name_should_require_overwrite_confirmation(
    authenticated_client: AsyncClient,
) -> None:
    """同名资源默认不直接覆盖，应返回明确冲突码供前端提示用户。"""

    workspace_id = await _create_workspace(authenticated_client, "资源同名冲突空间")

    first_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"old-png", "image/png")},
        data={"asset_type": "image", "tags": '["封面"]'},
    )
    assert first_response.status_code == 200

    conflict_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"new-png", "image/png")},
        data={"asset_type": "image", "tags": "[]"},
    )
    assert conflict_response.status_code == 409
    assert conflict_response.json()["code"] == "ASSET_NAME_CONFLICT"
    baseline = conflict_response.json()["data"]
    assert baseline == {"expected_asset_id": first_response.json()["id"], "expected_revision": 1}
    for change, status in (({"expected_asset_id": baseline["expected_asset_id"] + 1}, 409), ({}, 200), ({}, 409)):
        result = await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/assets/upload",
            files={"file": ("cover.png", b"new-png", "image/png")},
            data={"asset_type": "image", "overwrite": "true", **baseline, **change},
        )
        if status == 409:
            assert result.status_code == 409 and result.json()["code"] == "EDIT_CONFLICT"
        else:
            assert result.status_code == 200 and result.json()["revision"] == 2


async def test_asset_upload_same_name_should_overwrite_existing_asset(
    authenticated_client: AsyncClient,
) -> None:
    """确认覆盖后，应复用原资源记录并替换文件内容信息。"""

    workspace_id = await _create_workspace(authenticated_client, "资源同名覆盖空间")

    first_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"old-png", "image/png")},
        data={"asset_type": "image", "tags": '["封面"]', "description": "旧资源描述"},
    )
    assert first_response.status_code == 200
    first_payload = first_response.json()

    overwrite_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"new-png", "image/png")},
        data={"asset_type": "image", "tags": "[]", "overwrite": "true"},
    )
    assert overwrite_response.status_code == 200
    overwrite_payload = overwrite_response.json()
    assert overwrite_payload["id"] == first_payload["id"]
    assert overwrite_payload["name"] == "cover"
    assert overwrite_payload["file_hash"] != first_payload["file_hash"]
    assert overwrite_payload["file_size"] == len(b"new-png")
    assert overwrite_payload["tags"] == ["封面"]
    assert overwrite_payload["description"] == "旧资源描述"

    list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"asset_type": "image"},
    )
    assert list_response.status_code == 200
    assert len(list_response.json()["items"]) == 1


async def test_asset_upload_same_original_name_should_overwrite_renamed_asset(
    authenticated_client: AsyncClient,
) -> None:
    """即使资源 name 被改过，同文件名上传也应提示并覆盖原文件资源。"""

    workspace_id = await _create_workspace(authenticated_client, "资源同文件名覆盖空间")

    first_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"old-png", "image/png")},
        data={"asset_type": "image", "tags": '["封面"]'},
    )
    assert first_response.status_code == 200
    asset_id = first_response.json()["id"]

    rename_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{asset_id}",
        json={"name": "home-cover"},
    )
    assert rename_response.status_code == 200
    assert rename_response.json()["original_name"] == "cover.png"

    conflict_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"new-png", "image/png")},
        data={"asset_type": "image", "tags": "[]"},
    )
    assert conflict_response.status_code == 409
    assert conflict_response.json()["code"] == "ASSET_NAME_CONFLICT"

    overwrite_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"new-png", "image/png")},
        data={"asset_type": "image", "tags": "[]", "overwrite": "true"},
    )
    assert overwrite_response.status_code == 200
    overwrite_payload = overwrite_response.json()
    assert overwrite_payload["id"] == asset_id
    assert overwrite_payload["name"] == "home-cover"
    assert overwrite_payload["file_size"] == len(b"new-png")

    list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"asset_type": "image"},
    )
    assert list_response.status_code == 200
    assert len(list_response.json()["items"]) == 1


async def test_asset_replace_file_should_target_current_asset_by_id(
    authenticated_client: AsyncClient,
) -> None:
    """替换资源文件时，应按资源 ID 更新当前记录并保留逻辑名、标签和描述。"""

    workspace_id = await _create_workspace(authenticated_client, "资源定向替换空间")

    first_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", _build_png_header(800, 600), "image/png")},
        data={"asset_type": "image", "tags": '["封面"]', "description": "首页封面"},
    )
    assert first_response.status_code == 200
    first_payload = first_response.json()
    assert first_payload["approx_aspect_ratio"] == "4:3"
    assert first_payload["aspect_ratio_source"] == "auto"

    other_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("sidebar.png", b"other-png", "image/png")},
        data={"asset_type": "image", "tags": "[]"},
    )
    assert other_response.status_code == 200

    replace_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{first_payload['id']}/replace",
        files={"file": ("cover-v2.png", _build_png_header(1600, 900), "image/png")},
    )
    assert replace_response.status_code == 200
    replace_payload = replace_response.json()
    assert replace_payload["id"] == first_payload["id"]
    assert replace_payload["name"] == "cover"
    assert replace_payload["original_name"] == "cover-v2.png"
    assert replace_payload["file_hash"] != first_payload["file_hash"]
    assert replace_payload["file_size"] == len(_build_png_header(1600, 900))
    assert replace_payload["tags"] == ["封面"]
    assert replace_payload["description"] == "首页封面"
    assert replace_payload["approx_aspect_ratio"] == "16:9"
    assert replace_payload["aspect_ratio_source"] == "auto"

    manual_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{first_payload['id']}",
        json={"approx_aspect_ratio": "1:1"},
    )
    assert manual_response.status_code == 200, manual_response.text
    assert manual_response.json()["approx_aspect_ratio"] == "1:1"
    assert manual_response.json()["aspect_ratio_source"] == "manual"

    manual_replace_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{first_payload['id']}/replace",
        files={"file": ("cover-v3.png", _build_png_header(400, 300), "image/png")},
    )
    assert manual_replace_response.status_code == 200, manual_replace_response.text
    assert manual_replace_response.json()["original_name"] == "cover-v3.png"
    assert manual_replace_response.json()["approx_aspect_ratio"] == "1:1"
    assert manual_replace_response.json()["aspect_ratio_source"] == "manual"

    list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"asset_type": "image"},
    )
    assert list_response.status_code == 200
    assert len(list_response.json()["items"]) == 2


async def test_asset_replace_file_should_reject_wrong_type(
    authenticated_client: AsyncClient,
) -> None:
    """替换文件仍需遵守当前资源类型的扩展名校验。"""

    workspace_id = await _create_workspace(authenticated_client, "资源替换类型校验空间")

    upload_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"old-png", "image/png")},
        data={"asset_type": "image", "tags": "[]"},
    )
    assert upload_response.status_code == 200
    asset_id = upload_response.json()["id"]

    replace_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{asset_id}/replace",
        files={"file": ("font.ttf", b"font-data", "font/ttf")},
    )
    assert replace_response.status_code == 400
    assert replace_response.json()["code"] == "ASSET_FILE_TYPE_UNSUPPORTED"


async def test_asset_content_write_should_create_history_snapshot(authenticated_client: AsyncClient) -> None:
    """文本资源写入前应自动生成 archived 历史副本，并且默认列表不展示历史副本。"""

    workspace_id = await _create_workspace(authenticated_client, "资源内容历史空间")
    create_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/content",
        json={
            "asset_type": "icon",
            "name": "brand_icon",
            "original_name": "brand_icon.svg",
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M1 1"/></svg>',
            "tags": ["品牌"],
        },
    )
    assert create_response.status_code == 200
    asset_id = create_response.json()["id"]

    update_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{asset_id}/content",
        json={
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M2 2"/></svg>',
            "change_note": "测试写入",
        },
    )
    assert update_response.status_code == 200
    assert update_response.json()["file_hash"] != create_response.json()["file_hash"]

    active_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"asset_type": "icon"},
    )
    assert active_response.status_code == 200
    assert [item["id"] for item in active_response.json()["items"]] == [asset_id]

    history_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"status": "archived", "include_history": "true"},
    )
    assert history_response.status_code == 200
    history_items = [item for item in history_response.json()["items"] if item["source_asset_id"] == asset_id]
    assert len(history_items) == 1
    assert history_items[0]["history_kind"] == "write_snapshot"

    history_content_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets/{history_items[0]['id']}/content",
    )
    assert history_content_response.status_code == 200
    assert "M1 1" in history_content_response.json()["content"]


async def test_svg_image_content_should_be_editable_and_keep_image_render_type(
    authenticated_client: AsyncClient,
) -> None:
    """SVG 图片应作为 image 内容资源创建和写回，不进入图标分析链路。"""

    workspace_id = await _create_workspace(authenticated_client, "SVG 图片内容空间")
    create_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/content",
        json={
            "asset_type": "image",
            "name": "hero_illustration",
            "original_name": "hero_illustration.svg",
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 540"><rect width="960" height="540" fill="#eef2ff"/></svg>',
            "description": "封面主视觉插画",
            "tags": ["封面", "插画"],
        },
    )
    assert create_response.status_code == 200
    created_payload = create_response.json()
    asset_id = created_payload["id"]
    assert created_payload["asset_type"] == "image"
    assert created_payload["asset_role"] == "content"
    assert created_payload["render_type"] == "image"
    assert created_payload["content_type"] == "image/svg+xml"
    assert created_payload["content_editable"] is True
    assert created_payload["analysis_metadata"] is None
    assert created_payload["render_metadata"] == {
        "schema_version": 1,
        "kind": "asset_render_hint",
        "aspect_ratio": "16:9",
        "aspect_ratio_value": 1.7778,
        "aspect_ratio_source": "auto",
    }
    assert created_payload["approx_aspect_ratio"] == "16:9"
    assert created_payload["approx_aspect_ratio_value"] == 1.7778
    assert created_payload["aspect_ratio_source"] == "auto"

    async with get_session_factory()() as session:
        asset_mapping, asset_metadata = await ProjectArtifactBuilder(session).build_workspace_asset_snapshot(workspace_id)
    assert asset_mapping["hero_illustration"] == created_payload["file_hash"]
    manifest_metadata = asset_metadata["hero_illustration"]
    assert manifest_metadata["approx_aspect_ratio"] == "16:9"
    assert manifest_metadata["approx_aspect_ratio_value"] == 1.7778
    assert manifest_metadata["aspect_ratio_source"] == "auto"
    assert "render_metadata" not in manifest_metadata
    assert "width" not in manifest_metadata
    assert "height" not in manifest_metadata

    content_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets/{asset_id}/content",
    )
    assert content_response.status_code == 200
    assert "eef2ff" in content_response.json()["content"]

    next_content = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 540"><rect width="960" height="540" fill="#f8fafc"/></svg>'
    preview_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{asset_id}/content/preview",
        json={"content": next_content},
    )
    assert preview_response.status_code == 200
    assert preview_response.json()["changed"] is True
    assert "eef2ff" in preview_response.json()["unified_diff"]
    assert "f8fafc" in preview_response.json()["unified_diff"]

    update_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{asset_id}/content",
        json={"content": next_content, "change_note": "更新 SVG 图片"},
    )
    assert update_response.status_code == 200
    assert update_response.json()["render_type"] == "image"
    assert update_response.json()["file_hash"] != created_payload["file_hash"]

    history_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"status": "archived", "include_history": "true"},
    )
    assert history_response.status_code == 200
    history_items = [item for item in history_response.json()["items"] if item["source_asset_id"] == asset_id]
    assert len(history_items) == 1
    assert history_items[0]["asset_type"] == "image"
    assert history_items[0]["render_type"] == "image"


async def test_asset_manual_aspect_ratio_should_be_set_preserved_and_cleared(
    authenticated_client: AsyncClient,
) -> None:
    """人工近似比例可维护；内容变化时优先保留，清除后回退自动推断。"""

    workspace_id = await _create_workspace(authenticated_client, "资源比例维护空间")
    create_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/content",
        json={
            "asset_type": "image",
            "name": "manual_ratio_illustration",
            "original_name": "manual_ratio_illustration.svg",
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900"></svg>',
            "approx_aspect_ratio": "4:3",
        },
    )
    assert create_response.status_code == 200, create_response.text
    asset = create_response.json()
    assert asset["approx_aspect_ratio"] == "4:3"
    assert asset["aspect_ratio_source"] == "manual"

    update_content_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/content",
        json={
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900"><rect width="1600" height="900"/></svg>',
        },
    )
    assert update_content_response.status_code == 200, update_content_response.text
    assert update_content_response.json()["approx_aspect_ratio"] == "4:3"
    assert update_content_response.json()["aspect_ratio_source"] == "manual"

    clear_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}",
        json={"approx_aspect_ratio": None},
    )
    assert clear_response.status_code == 200, clear_response.text
    assert clear_response.json()["approx_aspect_ratio"] == "16:9"
    assert clear_response.json()["aspect_ratio_source"] == "auto"


async def test_mermaid_aspect_ratio_should_be_manual_only(
    authenticated_client: AsyncClient,
) -> None:
    """Mermaid 不自动推断比例，但允许人工设置和清除。"""

    workspace_id = await _create_workspace(authenticated_client, "Mermaid 比例维护空间")
    create_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/content",
        json={
            "asset_type": "mermaid",
            "name": "flow_chart",
            "original_name": "flow.mmd",
            "content": "flowchart TD\n  A --> B",
        },
    )
    assert create_response.status_code == 200, create_response.text
    asset = create_response.json()
    assert asset["render_metadata"] is None
    assert asset["approx_aspect_ratio"] is None

    update_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}",
        json={"approx_aspect_ratio": "16:9"},
    )
    assert update_response.status_code == 200, update_response.text
    assert update_response.json()["approx_aspect_ratio"] == "16:9"
    assert update_response.json()["aspect_ratio_source"] == "manual"

    list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"asset_type": "mermaid"},
    )
    assert list_response.status_code == 200
    assert list_response.json()["items"][0]["approx_aspect_ratio"] == "16:9"

    clear_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}",
        json={"approx_aspect_ratio": None},
    )
    assert clear_response.status_code == 200, clear_response.text
    assert clear_response.json()["render_metadata"] is None
    assert clear_response.json()["approx_aspect_ratio"] is None


async def test_asset_preview_artifact_should_expose_runtime_asset_config(
    authenticated_client: AsyncClient,
    runtime_service_headers,
) -> None:
    """文本资源、SVG 图片和 SVG 图标应能创建 Runtime 资源预览 artifact。"""

    workspace_id = await _create_workspace(authenticated_client, "资源预览空间")
    cases = [
        {
            "asset_type": "icon",
            "name": "preview_icon",
            "original_name": "preview_icon.svg",
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M1 1"/></svg>',
        },
        {
            "asset_type": "image",
            "name": "preview_illustration",
            "original_name": "preview_illustration.svg",
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 540"><rect width="960" height="540"/></svg>',
        },
        {
            "asset_type": "mermaid",
            "name": "preview_flow",
            "original_name": "preview_flow.mmd",
            "content": "flowchart TD\n  A[开始] --> B[结束]",
        },
    ]

    for item in cases:
        create_response = await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/assets/content",
            json={**item, "tags": []},
        )
        assert create_response.status_code == 200
        asset_payload = create_response.json()

        preview_response = await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/assets/{asset_payload['id']}/preview-artifact",
        )
        assert preview_response.status_code == 200
        preview_payload = preview_response.json()
        assert preview_payload["preview_kind"] == "asset"
        assert preview_payload["entry_descriptor"] == {"entry_type": "asset_host"}
        assert preview_payload["asset_id"] == asset_payload["id"]
        assert preview_payload["asset_name"] == item["name"]
        artifact_id = preview_payload["artifact_id"]

        manifest_response = await authenticated_client.get(
            f"/internal/runtime/preview-artifacts/{artifact_id}/manifest",
            headers=runtime_service_headers(artifact_id),
        )
        assert manifest_response.status_code == 200
        manifest = manifest_response.json()
        assert manifest["preview_kind"] == "asset"
        assert manifest["owner_scope"]["scope_type"] == "workspace_asset"
        assert manifest["owner_scope"]["asset_id"] == str(asset_payload["id"])
        assert manifest["entry_descriptor"] == {"entry_type": "asset_host"}
        assert manifest["assets"][item["name"]] == asset_payload["file_hash"]
        assert manifest["asset_metadata"][item["name"]]["render_type"] == item["asset_type"]

        config_response = await authenticated_client.get(
            f"/internal/runtime/preview-artifacts/{preview_payload['artifact_id']}/config-bundle",
            headers=runtime_service_headers(artifact_id),
        )
        assert config_response.status_code == 200
        asset_preview = config_response.json()["asset_preview"]
        assert asset_preview["asset_id"] == asset_payload["id"]
        assert asset_preview["name"] == item["name"]
        assert asset_preview["render_type"] == item["asset_type"]
        assert asset_preview["file_hash"] == asset_payload["file_hash"]


async def test_asset_archive_and_delete_rules_should_preserve_references(authenticated_client: AsyncClient) -> None:
    """删除必须先归档且无引用；归档资源仍能通过默认 manifest 解析引用。"""

    workspace_id = await _create_workspace(authenticated_client, "资源归档删除空间")
    project_response = await authenticated_client.post(
        "/api/projects",
        json={"workspace_id": workspace_id, "name": "资源引用项目", "status": "active"},
    )
    assert project_response.status_code == 200
    project_id = project_response.json()["id"]

    upload_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("logo.png", b"logo-png", "image/png")},
        data={"asset_type": "image", "tags": "[]"},
    )
    assert upload_response.status_code == 200
    asset_id = upload_response.json()["id"]

    active_delete_response = await authenticated_client.delete(
        f"/api/workspaces/{workspace_id}/assets/{asset_id}",
    )
    assert active_delete_response.status_code == 409
    assert active_delete_response.json()["code"] == "ASSET_DELETE_REQUIRES_ARCHIVE"

    page_response = await authenticated_client.post(
        "/api/pages",
        json={
            "workspace_id": workspace_id,
            "project_id": project_id,
            "title": "引用资源页面",
            "page_content": '<template><AssetImage name="logo" /></template>',
            "file_type": "vue",
            "status": "active",
        },
    )
    assert page_response.status_code == 200

    archive_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{asset_id}/archive",
        json={"archive_reason": "测试归档"},
    )
    assert archive_response.status_code == 200
    assert archive_response.json()["status"] == "archived"

    delete_response = await authenticated_client.delete(
        f"/api/workspaces/{workspace_id}/assets/{asset_id}",
    )
    assert delete_response.status_code == 409
    assert delete_response.json()["code"] == "ASSET_DELETE_FORBIDDEN"

    async with get_session_factory()() as session:
        asset_mapping, _ = await ProjectArtifactBuilder(session).build_workspace_asset_snapshot(workspace_id)
    assert asset_mapping["logo"] == upload_response.json()["file_hash"]


async def test_asset_batch_archive_and_delete_should_follow_status_rules(authenticated_client: AsyncClient) -> None:
    """批量操作应只允许 active 普通资源归档，archived/history 资源删除。"""

    workspace_id = await _create_workspace(authenticated_client, "资源批量管理空间")
    first_asset = await _create_svg_asset(authenticated_client, workspace_id, "batch_icon_first")
    second_asset = await _create_svg_asset(authenticated_client, workspace_id, "batch_icon_second")
    restore_asset = await _create_svg_asset(authenticated_client, workspace_id, "batch_icon_restore")
    history_source = await _create_svg_asset(authenticated_client, workspace_id, "batch_icon_history")

    archive_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-archive",
        json={"asset_ids": [first_asset["id"], second_asset["id"]], "archive_reason": "批量整理"},
    )
    assert archive_response.status_code == 200
    archive_payload = archive_response.json()
    assert archive_payload["succeeded_count"] == 2
    assert archive_payload["failed_count"] == 0
    assert archive_payload["asset_ids"] == [first_asset["id"], second_asset["id"]]

    archive_again_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-archive",
        json={"asset_ids": [first_asset["id"]]},
    )
    assert archive_again_response.status_code == 200
    assert archive_again_response.json()["succeeded_count"] == 0
    assert archive_again_response.json()["failures"][0]["code"] == "ASSET_ARCHIVE_REQUIRES_ACTIVE"

    archive_restore_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-archive",
        json={"asset_ids": [restore_asset["id"]], "archive_reason": "准备恢复"},
    )
    assert archive_restore_response.status_code == 200
    restore_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-restore",
        json={"asset_ids": [restore_asset["id"]], "restore_reason": "批量恢复"},
    )
    assert restore_response.status_code == 200
    assert restore_response.json()["succeeded_count"] == 1
    assert restore_response.json()["asset_ids"] == [restore_asset["id"]]
    restored_list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"status": "active", "keyword": "batch_icon_restore"},
    )
    assert restored_list_response.status_code == 200
    assert restored_list_response.json()["total"] == 1

    active_delete_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-delete",
        json={"asset_ids": [history_source["id"]]},
    )
    assert active_delete_response.status_code == 200
    assert active_delete_response.json()["succeeded_count"] == 0
    assert active_delete_response.json()["failures"][0]["code"] == "ASSET_DELETE_REQUIRES_ARCHIVE"

    update_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{history_source['id']}/content",
        json={
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M3 3"/></svg>',
            "change_note": "生成历史",
        },
    )
    assert update_response.status_code == 200
    history_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets",
        params={"status": "archived", "history_only": "true"},
    )
    assert history_response.status_code == 200
    history_id = history_response.json()["items"][0]["id"]

    delete_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-delete",
        json={"asset_ids": [first_asset["id"], second_asset["id"], history_id]},
    )
    assert delete_response.status_code == 200
    delete_payload = delete_response.json()
    assert delete_payload["succeeded_count"] == 3
    assert delete_payload["failed_count"] == 0
    assert delete_payload["asset_ids"] == [first_asset["id"], second_asset["id"], history_id]


async def test_asset_batch_delete_should_succeed_after_theme_hard_delete(
    authenticated_client: AsyncClient,
) -> None:
    """主题硬删除后不应残留资源外键，关联资源仍可批量删除。"""

    workspace_id = await _create_workspace(authenticated_client, "资源主题外键阻断空间")
    project_icon = await _create_svg_asset(authenticated_client, workspace_id, "theme_fk_icon")
    theme_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/themes",
        json={
            "key": "fk-theme",
            "name": "外键主题",
            "project_icon_asset_id": project_icon["id"],
            "palette": _theme_palette(),
        },
    )
    assert theme_response.status_code == 200

    delete_theme_response = await authenticated_client.delete(
        f"/api/workspaces/{workspace_id}/themes/{theme_response.json()['id']}",
    )
    assert delete_theme_response.status_code == 200

    archive_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{project_icon['id']}/archive",
        json={"archive_reason": "准备删除"},
    )
    assert archive_response.status_code == 200

    delete_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-delete",
        json={"asset_ids": [project_icon["id"]]},
    )
    assert delete_response.status_code == 200
    payload = delete_response.json()
    assert payload["succeeded_count"] == 1
    assert payload["failed_count"] == 0
    assert payload["asset_ids"] == [project_icon["id"]]


async def test_asset_batch_delete_should_cleanup_legacy_soft_deleted_theme_fk(
    authenticated_client: AsyncClient,
) -> None:
    """旧软删除主题残留资源外键时，批量删除应先清理旧主题记录。"""

    workspace_id = await _create_workspace(authenticated_client, "资源旧主题外键清理空间")
    project_icon = await _create_svg_asset(authenticated_client, workspace_id, "legacy_theme_fk_icon")
    theme_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/themes",
        json={
            "key": "legacy-fk-theme",
            "name": "旧外键主题",
            "project_icon_asset_id": project_icon["id"],
            "palette": _theme_palette(),
        },
    )
    assert theme_response.status_code == 200
    theme_id = theme_response.json()["id"]

    async with get_session_factory()() as session:
        theme = await session.get(WorkspaceTheme, theme_id)
        assert theme is not None
        theme.deleted_at = utc_now()
        await session.commit()

    archive_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{project_icon['id']}/archive",
        json={"archive_reason": "验证旧软删除主题清理"},
    )
    assert archive_response.status_code == 200

    delete_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-delete",
        json={"asset_ids": [project_icon["id"]]},
    )
    assert delete_response.status_code == 200
    assert delete_response.json()["succeeded_count"] == 1

    async with get_session_factory()() as session:
        assert await session.get(WorkspaceTheme, theme_id) is None


async def test_promoted_ai_image_asset_delete_should_keep_attachment_and_allow_repromote(
    authenticated_client: AsyncClient,
) -> None:
    """删除 AI 图片资源副本后应保留会话原图、校正历史，并允许重新保存。"""

    workspace_id = await _create_workspace(
        authenticated_client, "AI 图片资源独立生命周期空间"
    )
    session_factory = get_session_factory()
    async with session_factory() as session:
        user = await session.scalar(select(User).where(User.username == "admin"))
        assert user is not None
        user_id = user.id
        attachment_service = AgentImageAttachmentService(session, user_id=user_id)
        attachment = await attachment_service.register_tool_image(
            workspace_id=workspace_id,
            session_id="session-asset-lifecycle",
            run_id="run-asset-lifecycle",
            content=_build_png_header(1, 1),
            content_type="image/png",
            original_name="generated-lifecycle.png",
            tool_name="generate_image",
            tool_call_id="call-asset-lifecycle",
            source_payload={},
            operator_id=user_id,
        )
        (
            _,
            asset,
            created,
        ) = await attachment_service.promote_attachment_to_asset_with_result(
            workspace_id=workspace_id,
            session_id="session-asset-lifecycle",
            attachment_id=attachment.id,
            name="generated-lifecycle",
            description=None,
            tags=["generated"],
            overwrite=False,
            operator_id=user_id,
        )
        assert created is True
        original_asset_id = asset.id

    archive_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{original_asset_id}/archive",
        json={"archive_reason": "验证会话原图独立保留"},
    )
    assert archive_response.status_code == 200
    delete_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-delete",
        json={"asset_ids": [original_asset_id]},
    )
    assert delete_response.status_code == 200
    assert delete_response.json()["succeeded_count"] == 1

    original_history = [
        {
            "parts": [
                {
                    "part_kind": "tool-return",
                    "tool_name": "generate_image",
                    "tool_call_id": "call-asset-lifecycle",
                    "content": {
                        "status": "succeeded",
                        "attachments": [
                            {
                                "id": attachment.id,
                                "promoted_asset_id": original_asset_id,
                            }
                        ],
                        "assets": [
                            {"id": original_asset_id, "name": "generated-lifecycle"}
                        ],
                    },
                }
            ],
            "kind": "response",
        }
    ]
    async with session_factory() as session:
        stored_attachment = await session.get(AiAgentImageAttachment, attachment.id)
        assert stored_attachment is not None
        assert stored_attachment.status == "active"
        assert stored_attachment.promoted_asset_id is None
        assert stored_attachment.last_promoted_asset_id == original_asset_id
        assert stored_attachment.promoted_asset_deleted_at is not None
        _, content = await AgentImageAttachmentService(
            session, user_id=user_id
        ).read_attachment_content_by_id(attachment_id=attachment.id)
        assert content == _build_png_header(1, 1)
        reconciled = await reconcile_agent_image_asset_history(
            session=session,
            user_id=user_id,
            session_id="session-asset-lifecycle",
            message_json=original_history,
        )
        tool_result = reconciled[0]["parts"][0]["content"]
        assert tool_result["attachments"][0]["promoted_asset_id"] is None
        assert tool_result["attachments"][0]["promotion_status"] == "deleted"
        assert tool_result["assets"] == []
        assert (
            tool_result["deleted_assets"][0]["previous_asset_id"] == original_asset_id
        )
        assert "旧 resource_id" in reconciled[-1]["parts"][0]["content"]
        assert (
            original_history[0]["parts"][0]["content"]["assets"][0]["id"]
            == original_asset_id
        )

        attachment_service = AgentImageAttachmentService(session, user_id=user_id)
        (
            item,
            replacement_asset,
            created,
        ) = await attachment_service.promote_attachment_to_asset_with_result(
            workspace_id=workspace_id,
            session_id="session-asset-lifecycle",
            attachment_id=attachment.id,
            name="generated-lifecycle",
            description=None,
            tags=["generated"],
            overwrite=False,
            operator_id=user_id,
        )
        assert created is True
        assert item.promotion_status == "promoted"
        assert item.promoted_asset_id == replacement_asset.id

    blocked_delete_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-delete",
        json={"asset_ids": [replacement_asset.id]},
    )
    assert blocked_delete_response.status_code == 200
    assert (
        blocked_delete_response.json()["failures"][0]["code"]
        == "ASSET_DELETE_REQUIRES_ARCHIVE"
    )
    async with session_factory() as session:
        stored_attachment = await session.get(AiAgentImageAttachment, attachment.id)
        assert stored_attachment is not None
        assert stored_attachment.promoted_asset_id == replacement_asset.id
        assert stored_attachment.promoted_asset_deleted_at is None


async def test_primary_asset_delete_should_cleanup_history_and_render_hint_jobs(
    authenticated_client: AsyncClient,
) -> None:
    """删除归档主资源时应清理历史副本和技术回填任务，不留下外键阻断。"""

    workspace_id = await _create_workspace(authenticated_client, "资源技术引用清理空间")
    asset = await _create_svg_asset(
        authenticated_client, workspace_id, "technical_reference_icon"
    )
    update_response = await authenticated_client.put(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/content",
        json={
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M2 2"/></svg>',
            "change_note": "生成待清理历史",
        },
    )
    assert update_response.status_code == 200
    async with get_session_factory()() as session:
        history = await session.scalar(
            select(WorkspaceAsset).where(WorkspaceAsset.source_asset_id == asset["id"])
        )
        assert history is not None
        history_id = history.id
        job = AssetRenderHintBackfillJob(
            job_group_id="asset-delete-cleanup",
            workspace_id=workspace_id,
            asset_id=asset["id"],
            asset_type="icon",
            source="test",
            mode="missing",
            overwrite_manual=False,
            status="completed",
            attempt_count=1,
        )
        session.add(job)
        await session.commit()
        job_id = job.id

    archive_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/archive",
        json={"archive_reason": "清理主资源"},
    )
    assert archive_response.status_code == 200
    delete_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-delete",
        json={"asset_ids": [asset["id"]]},
    )
    assert delete_response.status_code == 200
    assert delete_response.json()["succeeded_count"] == 1
    async with get_session_factory()() as session:
        assert await session.get(WorkspaceAsset, asset["id"]) is None
        assert await session.get(WorkspaceAsset, history_id) is None
        assert await session.get(AssetRenderHintBackfillJob, job_id) is None


async def test_asset_package_export_and_import_should_preserve_metadata(
    authenticated_client: AsyncClient,
) -> None:
    """资源离线包应携带文件、标签、描述等元数据，并可导入到新工作空间。"""

    source_workspace_id = await _create_workspace(authenticated_client, "资源包源空间")
    target_workspace_id = await _create_workspace(authenticated_client, "资源包目标空间")
    create_response = await authenticated_client.post(
        f"/api/workspaces/{source_workspace_id}/assets/content",
        json={
            "asset_type": "image",
            "name": "资源包封面",
            "original_name": "package_hero.svg",
            "description": "资源包封面图",
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><rect width="16" height="16"/></svg>',
            "tags": ["封面", "可复用"],
        },
    )
    assert create_response.status_code == 200
    source_asset = create_response.json()
    assert source_asset["render_metadata"] == {
        "schema_version": 1,
        "kind": "asset_render_hint",
        "aspect_ratio": "1:1",
        "aspect_ratio_value": 1.0,
        "aspect_ratio_source": "auto",
    }

    export_response = await authenticated_client.post(
        f"/api/workspaces/{source_workspace_id}/assets/export-package",
        json={"asset_ids": [source_asset["id"]]},
    )
    assert export_response.status_code == 200
    assert export_response.headers["content-type"] == "application/zip"
    assert "filename*=UTF-8''" in export_response.headers["content-disposition"]

    with zipfile.ZipFile(io.BytesIO(export_response.content)) as archive:
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        assert manifest["package_kind"] == "workspace-assets"
        exported_asset = manifest["assets"][0]
        assert exported_asset["name"] == "资源包封面"
        assert exported_asset["description"] == "资源包封面图"
        assert exported_asset["tags"] == ["封面", "可复用"]
        asset_json = json.loads(archive.read(f"assets/{exported_asset['entry_key']}/asset.json").decode("utf-8"))
        assert asset_json["asset_type"] == "image"
        assert asset_json["render_metadata"] == source_asset["render_metadata"]

    import_response = await authenticated_client.post(
        f"/api/workspaces/{target_workspace_id}/assets/import-package",
        files={"archive": ("workspace-assets.zip", export_response.content, "application/zip")},
    )
    assert import_response.status_code == 200
    import_payload = import_response.json()
    assert import_payload["imported_count"] == 1
    assert import_payload["failed_count"] == 0
    assert import_payload["assets"][0]["action"] == "create"

    list_response = await authenticated_client.get(
        f"/api/workspaces/{target_workspace_id}/assets",
        params={"asset_type": "image"},
    )
    assert list_response.status_code == 200
    imported_asset = list_response.json()["items"][0]
    assert imported_asset["name"] == "资源包封面"
    assert imported_asset["description"] == "资源包封面图"
    assert imported_asset["tags"] == ["封面", "可复用"]
    assert imported_asset["file_hash"] == source_asset["file_hash"]
    assert imported_asset["render_metadata"] == source_asset["render_metadata"]
    assert imported_asset["approx_aspect_ratio"] == "1:1"


async def test_asset_content_validation_should_reject_unsafe_svg(authenticated_client: AsyncClient) -> None:
    """SVG 内容生成应拒绝脚本、事件属性、foreignObject 和远程引用。"""

    workspace_id = await _create_workspace(authenticated_client, "资源安全空间")
    cases = [
        ("icon", "unsafe_icon", "unsafe_icon.svg"),
        ("image", "unsafe_image", "unsafe_image.svg"),
    ]

    for asset_type, name, original_name in cases:
        response = await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/assets/content",
            json={
                "asset_type": asset_type,
                "name": name,
                "original_name": original_name,
                "content": '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
                "tags": [],
            },
        )
        assert response.status_code == 400
        assert response.json()["code"] == "SVG_CONTENT_UNSAFE"


async def test_bitmap_image_content_create_should_fail(authenticated_client: AsyncClient) -> None:
    """位图 image 不能通过文本内容接口生成。"""

    workspace_id = await _create_workspace(authenticated_client, "位图图片拒绝空间")
    response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/content",
        json={
            "asset_type": "image",
            "name": "bitmap_image",
            "original_name": "bitmap_image.png",
            "content": "not-svg",
            "tags": [],
        },
    )
    assert response.status_code == 400
    assert response.json()["code"] == "IMAGE_BITMAP_EDIT_UNSUPPORTED"


async def _create_svg_asset(authenticated_client: AsyncClient, workspace_id: int, name: str) -> dict:
    """创建可编辑 SVG 图标资源，供资源 API 测试复用。"""

    response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/content",
        json={
            "asset_type": "icon",
            "name": name,
            "original_name": f"{name}.svg",
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="M1 1"/></svg>',
            "tags": [],
        },
    )
    assert response.status_code == 200
    return response.json()


def _theme_palette() -> dict:
    """构造主题接口所需的最小色板。"""

    return {
        "text": {"primary": "#111111", "secondary": "#333333", "invert": "#ffffff"},
        "background": {"default": "#ffffff", "invert": "#111111"},
        "border": {"default": "#d1d5db", "subtle": "#e5e7eb"},
        "link": {"default": "#2563eb", "hover": "#1d4ed8", "visited": "#7c3aed"},
        "accent": ["#2563eb"],
    }


async def test_single_and_batch_delete_error_alignment_and_readonly_list_lock_free(
    authenticated_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """单删与批删返回一致的结构化 blocking_reasons 与汇总文案；只读列表接口不触发行写锁。"""

    workspace_id = await _create_workspace(authenticated_client, "阻断协议对齐空间")
    project_resp = await authenticated_client.post(
        "/api/projects",
        json={"workspace_id": workspace_id, "name": "协议对齐项目", "status": "active"},
    )
    assert project_resp.status_code == 200
    project_id = project_resp.json()["id"]

    blocked_icon = await _create_svg_asset(authenticated_client, workspace_id, "aligned_blocked_icon")
    theme_icon = await _create_svg_asset(authenticated_client, workspace_id, "aligned_theme_icon")
    assert (
        await authenticated_client.post(
            "/api/pages",
            json={
                "workspace_id": workspace_id,
                "project_id": project_id,
                "title": "Helper 引用页",
                "page_content": "<script setup>const src = useAssetSrc('aligned_blocked_icon')</script><template><div /></template>",
                "file_type": "vue",
                "status": "active",
            },
        )
    ).status_code == 200
    assert (
        await authenticated_client.patch(
            f"/api/projects/{project_id}",
            json={"build_extra_assets_json": {"asset_names": ["aligned_blocked_icon"]}},
        )
    ).status_code == 200
    assert (
        await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/themes",
            json={
                "key": "lock-check-theme",
                "name": "列表锁检查主题",
                "project_icon_asset_id": theme_icon["id"],
                "palette": _theme_palette(),
            },
        )
    ).status_code == 200

    # 只读 GET /assets 不触发任何 acquire_row_write_lock。
    def _forbid_write_lock(*_args, **_kwargs):  # pragma: no cover
        raise AssertionError("GET /assets 只读接口禁止获取行写锁")

    monkeypatch.setattr("app.services.font_reference_guard.acquire_row_write_lock", _forbid_write_lock)
    list_resp = await authenticated_client.get(f"/api/workspaces/{workspace_id}/assets")
    assert list_resp.status_code == 200
    items_by_id = {item["id"]: item for item in list_resp.json()["items"]}
    assert items_by_id[theme_icon["id"]]["delete_block_reason"] == "已被主题引用，不可删除。"
    assert items_by_id[blocked_icon["id"]]["delete_block_reason"] is None

    # /references 同时返回 total_count、can_delete、project_build_extra_asset_count 与 blocking_reasons。
    assert (
        await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/assets/{blocked_icon['id']}/archive",
            json={"archive_reason": "测试协议"},
        )
    ).status_code == 200
    ref_resp = await authenticated_client.get(f"/api/workspaces/{workspace_id}/assets/{blocked_icon['id']}/references")
    assert ref_resp.status_code == 200
    ref_payload = ref_resp.json()
    assert ref_payload["page_count"] == 1
    assert ref_payload["project_build_extra_asset_count"] == 1
    assert ref_payload["total_count"] == 2
    assert ref_payload["has_references"] is True
    assert ref_payload["can_delete"] is False

    single_resp = await authenticated_client.delete(
        f"/api/workspaces/{workspace_id}/assets/{blocked_icon['id']}",
    )
    assert single_resp.status_code == 409
    single_payload = single_resp.json()
    assert single_payload["code"] == "ASSET_DELETE_FORBIDDEN"

    batch_resp = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-delete",
        json={"asset_ids": [blocked_icon["id"]]},
    )
    assert batch_resp.status_code == 200
    batch_failure = batch_resp.json()["failures"][0]
    assert batch_failure["code"] == "ASSET_DELETE_FORBIDDEN"
    assert batch_failure["detail"] == single_payload["message"]
    assert batch_failure["blocking_reasons"] == single_payload["data"]["blocking_reasons"]


async def test_batch_delete_concurrent_reference_window_protects_newly_referenced_assets(
    authenticated_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """批量预检通过后、逐项删除提交前并发新增页面或构建额外资源引用，必须在事务复核中被拦下且不影响其余删除。"""

    workspace_id = await _create_workspace(authenticated_client, "批删并发窗口空间")
    project_resp = await authenticated_client.post(
        "/api/projects",
        json={"workspace_id": workspace_id, "name": "并发窗口项目", "status": "active"},
    )
    assert project_resp.status_code == 200
    project_id = project_resp.json()["id"]

    race_page_asset = await _create_svg_asset(authenticated_client, workspace_id, "race_page_icon")
    race_extra_asset = await _create_svg_asset(authenticated_client, workspace_id, "race_extra_icon")
    safe_asset = await _create_svg_asset(authenticated_client, workspace_id, "race_safe_icon")

    for item in (race_page_asset, race_extra_asset, safe_asset):
        assert (
            await authenticated_client.post(
                f"/api/workspaces/{workspace_id}/assets/{item['id']}/archive",
                json={"archive_reason": "准备并发删除"},
            )
        ).status_code == 200

    original_delete = AssetService.delete_asset
    injected = False

    async def _delete_with_concurrent_writer(self: AssetService, target_workspace_id: int, target_asset_id: int) -> None:
        nonlocal injected
        if not injected and target_asset_id in {race_page_asset["id"], race_extra_asset["id"]}:
            injected = True
            # 模拟批前预检之后、单条事务加行锁之前，另一个并发请求新增页面与构建额外资源引用。
            page_resp = await authenticated_client.post(
                "/api/pages",
                json={
                    "workspace_id": workspace_id,
                    "project_id": project_id,
                    "title": "并发写入页",
                    "page_content": '<template><Icon name="race_page_icon" /></template>',
                    "file_type": "vue",
                    "status": "active",
                },
            )
            assert page_resp.status_code == 200, page_resp.text
            patch_resp = await authenticated_client.patch(
                f"/api/projects/{project_id}",
                json={"build_extra_assets_json": {"asset_names": ["race_extra_icon"]}},
            )
            assert patch_resp.status_code == 200, patch_resp.text
        await original_delete(self, target_workspace_id, target_asset_id)

    monkeypatch.setattr(AssetService, "delete_asset", _delete_with_concurrent_writer)

    batch_resp = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/batch-delete",
        json={"asset_ids": [race_page_asset["id"], race_extra_asset["id"], safe_asset["id"]]},
    )
    assert batch_resp.status_code == 200, batch_resp.text
    payload = batch_resp.json()
    assert payload["succeeded_count"] == 1
    assert payload["failed_count"] == 2
    assert payload["asset_ids"] == [safe_asset["id"]]
    failures_by_id = {item["asset_id"]: item for item in payload["failures"]}
    assert failures_by_id[race_page_asset["id"]]["code"] == "ASSET_DELETE_FORBIDDEN"
    assert failures_by_id[race_extra_asset["id"]]["code"] == "ASSET_DELETE_FORBIDDEN"

    # 被拦下的资源仍完好保留，安全资源已被删除。
    async with get_session_factory()() as session:
        assert await session.get(WorkspaceAsset, race_page_asset["id"]) is not None
        assert await session.get(WorkspaceAsset, race_extra_asset["id"]) is not None
        assert await session.get(WorkspaceAsset, safe_asset["id"]) is None


async def test_historical_component_version_missing_assets_degradation_and_restore_confirm(
    authenticated_client: AsyncClient,
) -> None:
    """WP5：历史组件版本失去资源后，查看源码附带告警、历史预览可降级、恢复草稿默认 409 且可二次确认恢复。"""

    workspace_id = await _create_workspace(authenticated_client, "历史版本降级空间")
    old_icon = await _create_svg_asset(authenticated_client, workspace_id, "hist_old_icon")
    old_img_resp = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/content",
        json={
            "asset_type": "image",
            "name": "hist_old_img",
            "original_name": "hist_old_img.svg",
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"></svg>',
            "tags": [],
        },
    )
    assert old_img_resp.status_code == 200
    old_img = old_img_resp.json()

    font_upload_resp = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        data={"asset_type": "font", "name": "hist_old_font"},
        files={"file": ("hist_old_font.woff2", b"wOF2dummyfontbytes", "font/woff2")},
    )
    assert font_upload_resp.status_code == 200, font_upload_resp.text
    old_font = font_upload_resp.json()
    font_create_resp = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/fonts",
        json={
            "asset_id": old_font["id"],
            "family_name": "HistOldFont",
            "font_weight": "400",
            "font_style": "normal",
            "font_display": "swap",
            "status": "active",
        },
    )
    assert font_create_resp.status_code == 200, font_create_resp.text
    font_config_id = font_create_resp.json()["id"]

    # 创建组件并发布 v1（引用 old_icon、old_img、old_font）。
    comp_resp = await authenticated_client.post(
        "/api/components",
        json={
            "workspace_id": workspace_id,
            "name": "历史降级测试组件",
            "import_name": "HistDegradeCard",
            "component_type": "内容组件",
            "preview_schema": '{"props":{"height":{"type":"number","label":"高度","default":240}}}',
            "content": (
                "<script setup>\n"
                "const fontFamily = useAssetFontFamily('hist_old_font')\n"
                "</script>\n"
                "<template>\n"
                '  <div><Icon name="hist_old_icon" /><AssetImage name="hist_old_img" /></div>\n'
                "</template>"
            ),
        },
    )
    assert comp_resp.status_code == 200, comp_resp.text
    component_id = comp_resp.json()["id"]
    pub_v1 = await authenticated_client.post(
        f"/api/components/{component_id}/publish",
        json={"release_name": "v1"},
    )
    assert pub_v1.status_code == 200, pub_v1.text

    # 更新草稿并发布 v2（不再引用上述旧资源）。
    update_v2 = await authenticated_client.patch(
        f"/api/components/{component_id}",
        json={"content": "<template><div>clean v2</div></template>"},
    )
    assert update_v2.status_code == 200, update_v2.text
    pub_v2 = await authenticated_client.post(
        f"/api/components/{component_id}/publish",
        json={"release_name": "v2"},
    )
    assert pub_v2.status_code == 200, pub_v2.text

    # 归档并删除全部 3 个旧资源（v1 已不再阻断删除）。
    for item in (old_icon, old_img):
        assert (
            await authenticated_client.post(
                f"/api/workspaces/{workspace_id}/assets/{item['id']}/archive",
                json={"archive_reason": "清理旧版资源"},
            )
        ).status_code == 200
        assert (
            await authenticated_client.delete(f"/api/workspaces/{workspace_id}/assets/{item['id']}")
        ).status_code == 204

    assert (
        await authenticated_client.delete(
            f"/api/workspaces/{workspace_id}/fonts/{font_config_id}",
            params={"delete_asset": "true"},
        )
    ).status_code == 200

    # 1. GET /versions/1 返回 200 且携带 missing_asset_names 与 warnings。
    v1_content_resp = await authenticated_client.get(f"/api/components/{component_id}/versions/1")
    assert v1_content_resp.status_code == 200, v1_content_resp.text
    v1_payload = v1_content_resp.json()
    assert v1_payload["missing_asset_names"] == ["hist_old_font", "hist_old_icon", "hist_old_img"]
    assert len(v1_payload["warnings"]) == 1
    assert "hist_old_icon" in v1_payload["warnings"][0]

    # 2. POST /versions/1/preview-artifact 历史版本降级预览返回 200 并返回缺失告警；当前版本仍严格校验。
    v1_preview_resp = await authenticated_client.post(f"/api/components/{component_id}/versions/1/preview-artifact")
    assert v1_preview_resp.status_code == 200, v1_preview_resp.text
    v1_preview_payload = v1_preview_resp.json()
    assert v1_preview_payload["missing_asset_names"] == ["hist_old_font", "hist_old_icon", "hist_old_img"]
    assert len(v1_preview_payload["warnings"]) == 1

    # 3. POST /versions/1/restore-to-draft 默认 409 COMPONENT_VERSION_MISSING_ASSETS；allow_missing_assets=true 放行。
    restore_blocked = await authenticated_client.post(
        f"/api/components/{component_id}/versions/1/restore-to-draft",
        json={"change_note": "尝试恢复"},
    )
    assert restore_blocked.status_code == 409, restore_blocked.text
    restore_blocked_payload = restore_blocked.json()
    assert restore_blocked_payload["code"] == "COMPONENT_VERSION_MISSING_ASSETS"
    assert restore_blocked_payload["data"]["missing_asset_names"] == ["hist_old_font", "hist_old_icon", "hist_old_img"]

    restore_forced = await authenticated_client.post(
        f"/api/components/{component_id}/versions/1/restore-to-draft",
        json={"change_note": "确认带缺失资源恢复", "allow_missing_assets": True},
    )
    assert restore_forced.status_code == 200, restore_forced.text
    assert 'name="hist_old_icon"' in restore_forced.json()["content"]

    # 对比验证：当前最新版本若缺失图标资源仍应严格报错 400（不降级）。
    strict_icon = await _create_svg_asset(authenticated_client, workspace_id, "strict_curr_icon")
    strict_comp_resp = await authenticated_client.post(
        "/api/components",
        json={
            "workspace_id": workspace_id,
            "name": "当前版严格校验组件",
            "import_name": "StrictCurrCard",
            "component_type": "内容组件",
            "preview_schema": '{"props":{"height":{"type":"number","label":"高度","default":240}}}',
            "content": '<template><Icon name="strict_curr_icon" /></template>',
        },
    )
    assert strict_comp_resp.status_code == 200
    strict_id = strict_comp_resp.json()["id"]
    assert (
        await authenticated_client.post(f"/api/components/{strict_id}/publish", json={"release_name": "v1"})
    ).status_code == 200
    # 模拟工作空间资源被意外移除后，当前发布版本仍不走历史版本降级。
    async with get_session_factory()() as session:
        target_asset = await session.get(WorkspaceAsset, strict_icon["id"])
        assert target_asset is not None
        await session.delete(target_asset)
        await session.commit()
    strict_preview = await authenticated_client.post(f"/api/components/{strict_id}/versions/1/preview-artifact")
    assert strict_preview.status_code == 400
    assert strict_preview.json()["code"] == "PREVIEW_ICON_ASSET_MISSING"
