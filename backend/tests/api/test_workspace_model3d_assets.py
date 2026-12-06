"""文件功能：验证三维资源（model3d）的上传、替换基线、覆盖拦截与受保护交付行为。"""

from __future__ import annotations

import io
import json
import struct
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from starlette.datastructures import UploadFile

from app.core.exceptions import AppException
from app.core.time_utils import utc_now
from app.db.session import get_session_factory
from app.models.asset import WorkspaceAsset
from app.models.asset_binding import AssetReferenceBinding
from app.models.enums import RecordStatus
from app.services.asset_binding_service import (
    OWNER_KIND_RELEASE,
    OWNER_KIND_RENDER_REQUEST,
    AssetBindingService,
)
from app.services.asset_service import AssetService

_JSON_CHUNK_TYPE = 0x4E4F534A
_BIN_CHUNK_TYPE = 0x004E4942


def _pad4(data: bytes, pad: bytes = b"\x00") -> bytes:
    """按 4 字节对齐填充。"""

    if len(data) % 4:
        data = data + pad * (4 - len(data) % 4)
    return data


def _build_glb(json_doc: dict, bin_chunk: bytes | None = None) -> bytes:
    """构造测试用 GLB 字节。"""

    json_bytes = _pad4(json.dumps(json_doc).encode("utf-8"), b" ")
    chunks = struct.pack("<II", len(json_bytes), _JSON_CHUNK_TYPE) + json_bytes
    if bin_chunk is not None:
        bin_bytes = _pad4(bin_chunk)
        chunks += struct.pack("<II", len(bin_bytes), _BIN_CHUNK_TYPE) + bin_bytes
    return b"glTF" + struct.pack("<II", 2, 12 + len(chunks)) + chunks


def _valid_glb(marker: float = 0.0) -> bytes:
    """构造最小合法 GLB；marker 用于生成不同哈希。"""

    positions = struct.pack("<9f", marker, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    gltf = {
        "asset": {"version": "2.0", "generator": "model3d-api-test"},
        "buffers": [{"byteLength": len(positions)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(positions)}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "nodes": [{"mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    return _build_glb(gltf, positions)


async def _create_workspace(authenticated_client: AsyncClient, name: str) -> int:
    """创建测试工作空间并返回主键。"""

    response = await authenticated_client.post("/api/workspaces", json={"name": name, "status": "active"})
    assert response.status_code == 200
    return response.json()["id"]


async def _upload_model3d(authenticated_client: AsyncClient, workspace_id: int, *, name: str = "product", payload: bytes | None = None) -> dict:
    """上传三维资源并返回接口响应。"""

    response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": (f"{name}.glb", payload or _valid_glb(), "model/gltf-binary")},
        data={"asset_type": "model3d", "tags": "[]", "name": name},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_model3d_upload_produces_summary_and_protected_delivery(
    authenticated_client: AsyncClient,
) -> None:
    """上传三维资源后应返回 model3d 摘要，并通过受保护链路交付原始字节。"""

    workspace_id = await _create_workspace(authenticated_client, "三维资源交付空间")
    payload = _valid_glb()
    asset = await _upload_model3d(authenticated_client, workspace_id, payload=payload)

    assert asset["asset_type"] == "model3d"
    assert asset["asset_role"] == "content"
    assert asset["render_type"] == "model3d"
    assert asset["content_type"] == "model/gltf-binary"
    assert asset["content_editable"] is False
    analysis = asset["analysis_metadata"]
    assert analysis["kind"] == "model3d"
    assert analysis["model3d"]["format"] == "glb"
    assert analysis["model3d"]["scene_count"] == 1
    assert analysis["model3d"]["validation_profile"] == "model3d-glb-v2"

    # 列表按类型筛选可命中。
    list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets", params={"asset_type": "model3d"}
    )
    assert list_response.status_code == 200
    assert [item["name"] for item in list_response.json()["items"]] == ["product"]

    # 原始下载字节与上传一致，并支持 ETag/304 与 Range。
    file_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/file"
    )
    assert file_response.status_code == 200
    assert file_response.content == payload
    assert file_response.headers["content-type"].startswith("model/gltf-binary")
    assert file_response.headers["etag"] == f'"{asset["file_hash"]}"'

    not_modified = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/file",
        headers={"If-None-Match": file_response.headers["etag"]},
    )
    assert not_modified.status_code == 304

    partial = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/file",
        headers={"Range": "bytes=0-3"},
    )
    assert partial.status_code == 206
    assert partial.content == b"glTF"

    # 预览 artifact 的 P 票据只读当前 manifest 成员。
    preview_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/preview-artifact"
    )
    assert preview_response.status_code == 200
    preview_url = preview_response.json()["preview_url"]
    token = parse_qs(urlparse(preview_url).query)["token"][0]
    artifact_id = preview_response.json()["artifact_id"]
    asset_read = await authenticated_client.get(
        f"/preview/artifacts/{artifact_id}/assets/{asset['file_hash']}",
        params={"token": token},
    )
    assert asset_read.status_code == 200
    assert asset_read.content == payload
    # manifest 外 hash 被拒绝。
    outside_hash = await authenticated_client.get(
        f"/preview/artifacts/{artifact_id}/assets/{'0' * 64}",
        params={"token": token},
    )
    assert outside_hash.status_code in {403, 404}


async def test_model3d_upload_rejects_invalid_bytes_without_side_effects(
    authenticated_client: AsyncClient,
) -> None:
    """非法 GLB 被拒绝且不产生资源记录。"""

    workspace_id = await _create_workspace(authenticated_client, "三维资源拒绝空间")
    response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("broken.glb", b"not-a-glb-at-all", "model/gltf-binary")},
        data={"asset_type": "model3d", "tags": "[]"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "MODEL3D_FORMAT_INVALID"

    list_response = await authenticated_client.get(
        f"/api/workspaces/{workspace_id}/assets", params={"asset_type": "model3d"}
    )
    assert list_response.json()["total"] == 0


async def test_model3d_upload_must_use_replace_flow_instead_of_overwrite(
    authenticated_client: AsyncClient,
) -> None:
    """对已有三维资源的通用覆盖上传返回明确冲突并指向按 ID 替换。"""

    workspace_id = await _create_workspace(authenticated_client, "三维资源覆盖拦截空间")
    asset = await _upload_model3d(authenticated_client, workspace_id)

    overwrite_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("product.glb", _valid_glb(1.0), "model/gltf-binary")},
        data={"asset_type": "model3d", "tags": "[]", "name": "product", "overwrite": "true"},
    )
    assert overwrite_response.status_code == 409
    assert overwrite_response.json()["code"] == "MODEL3D_OVERWRITE_REQUIRES_REPLACE"

    # 其他类型上传同名也不算可覆盖目标。
    cross_type_response = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("product.png", b"fake-png", "image/png")},
        data={"asset_type": "image", "tags": "[]", "name": "product", "overwrite": "true"},
    )
    assert cross_type_response.status_code == 409
    assert cross_type_response.json()["code"] == "MODEL3D_OVERWRITE_REQUIRES_REPLACE"

    # 当前记录保持原文件。
    current = await authenticated_client.get(f"/api/workspaces/{workspace_id}/assets/{asset['id']}/file")
    assert current.content == _valid_glb()


async def test_model3d_replace_requires_baseline_and_creates_history(
    authenticated_client: AsyncClient,
) -> None:
    """三维替换缺基线返回 422；基线不匹配返回 409；成功替换生成历史副本。"""

    workspace_id = await _create_workspace(authenticated_client, "三维资源替换空间")
    asset = await _upload_model3d(authenticated_client, workspace_id)
    next_payload = _valid_glb(2.0)

    missing_baseline = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/replace",
        files={"file": ("product.glb", next_payload, "model/gltf-binary")},
    )
    assert missing_baseline.status_code == 422
    assert missing_baseline.json()["code"] == "MODEL3D_REPLACE_BASELINE_REQUIRED"

    stale_baseline = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/replace",
        files={"file": ("product.glb", next_payload, "model/gltf-binary")},
        data={"expected_file_hash": "f" * 64},
    )
    assert stale_baseline.status_code == 409
    assert stale_baseline.json()["code"] == "ASSET_VERSION_CONFLICT"
    unchanged = await authenticated_client.get(f"/api/workspaces/{workspace_id}/assets/{asset['id']}/file")
    assert unchanged.content == _valid_glb()

    replaced = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/replace",
        files={"file": ("product.glb", next_payload, "model/gltf-binary")},
        data={"expected_file_hash": asset["file_hash"]},
    )
    assert replaced.status_code == 200, replaced.text
    updated = replaced.json()
    assert updated["file_hash"] != asset["file_hash"]
    assert updated["name"] == "product"
    assert updated["analysis_metadata"]["kind"] == "model3d"

    current = await authenticated_client.get(f"/api/workspaces/{workspace_id}/assets/{asset['id']}/file")
    assert current.content == next_payload

    # 历史副本保留旧文件指针。
    async with get_session_factory()() as session:
        history_count = await session.scalar(
            select(func.count())
            .select_from(WorkspaceAsset)
            .where(WorkspaceAsset.source_asset_id == asset["id"])
            .where(WorkspaceAsset.file_hash == asset["file_hash"])
        )
    assert history_count == 1

    # 旧基线再次提交必须失败，不能按旧视图覆盖新文件。
    repeated = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/replace",
        files={"file": ("product.glb", _valid_glb(3.0), "model/gltf-binary")},
        data={"expected_file_hash": asset["file_hash"]},
    )
    assert repeated.status_code == 409
    assert repeated.json()["code"] == "ASSET_VERSION_CONFLICT"


async def test_non_model3d_replace_keeps_legacy_call_compatibility(
    authenticated_client: AsyncClient,
) -> None:
    """其他资源类型不携带基线时保持旧调用行为。"""

    workspace_id = await _create_workspace(authenticated_client, "普通资源替换兼容空间")
    upload = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/upload",
        files={"file": ("cover.png", b"fake-png", "image/png")},
        data={"asset_type": "image", "tags": "[]", "name": "cover"},
    )
    assert upload.status_code == 200
    asset = upload.json()

    replaced = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{asset['id']}/replace",
        files={"file": ("cover.png", b"fake-png-v2", "image/png")},
    )
    assert replaced.status_code == 200
    assert replaced.json()["file_hash"] != asset["file_hash"]


async def test_model3d_replace_cas_rejects_when_row_changed_before_commit(
    authenticated_client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """条件更新在提交前发现基线已被并发改写时整体回滚，不产生历史或指针变更。"""

    workspace_id = await _create_workspace(authenticated_client, "三维资源并发空间")
    asset = await _upload_model3d(authenticated_client, workspace_id)

    async with get_session_factory()() as session:
        service = AssetService(session)
        original_snapshot = service._create_history_snapshot

        async def sabotaged_snapshot(target: WorkspaceAsset, *, reason: str | None = None) -> WorkspaceAsset:
            """模拟并发写入者在条件更新前已改写基线。"""

            history = await original_snapshot(target, reason=reason)
            await session.execute(
                WorkspaceAsset.__table__.update()
                .where(WorkspaceAsset.id == target.id)
                .values(file_hash="e" * 64, file_name="concurrent-writer.bin")
            )
            return history

        monkeypatch.setattr(service, "_create_history_snapshot", sabotaged_snapshot)
        upload = UploadFile(io.BytesIO(_valid_glb(9.0)), filename="product.glb", size=len(_valid_glb(9.0)))
        with pytest.raises(AppException) as exc_info:
            await service.replace_asset_file(
                workspace_id,
                asset["id"],
                upload,
                expected_file_hash=asset["file_hash"],
            )
        assert exc_info.value.code == "ASSET_VERSION_CONFLICT"
        assert exc_info.value.status_code == 409

    # 回滚后当前记录仍是原文件，且未残留本次历史副本。
    async with get_session_factory()() as session:
        current = await session.scalar(select(WorkspaceAsset).where(WorkspaceAsset.id == asset["id"]))
        assert current is not None
        assert current.file_hash == asset["file_hash"]
        assert current.status == RecordStatus.ACTIVE.value
        history_count = await session.scalar(
            select(func.count()).select_from(WorkspaceAsset).where(WorkspaceAsset.source_asset_id == asset["id"])
        )
    assert history_count == 0


async def test_preview_artifact_scopes_bindings_and_protects_archived_model3d(
    authenticated_client: AsyncClient,
) -> None:
    """无关预览不锁定空间其它 3D 模型；真实引用的归档 3D 模型在有效期内受保护，到期后可删。"""

    workspace_id = await _create_workspace(authenticated_client, "三维预览精确绑定空间")
    used_model = await _upload_model3d(authenticated_client, workspace_id, name="used_model", payload=_valid_glb(1.0))
    unrelated_model = await _upload_model3d(
        authenticated_client, workspace_id, name="unrelated_model", payload=_valid_glb(2.0)
    )
    archived_first_model = await _upload_model3d(
        authenticated_client, workspace_id, name="archived_first_model", payload=_valid_glb(3.0)
    )
    unrelated_icon_resp = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/content",
        json={
            "asset_type": "icon",
            "name": "plain_icon",
            "original_name": "plain_icon.svg",
            "content": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M1 1"/></svg>',
            "tags": [],
        },
    )
    assert unrelated_icon_resp.status_code == 200
    plain_icon = unrelated_icon_resp.json()

    project_resp = await authenticated_client.post(
        "/api/projects",
        json={"workspace_id": workspace_id, "name": "3D 预览项目", "status": "active"},
    )
    assert project_resp.status_code == 200
    project_id = project_resp.json()["id"]

    page_resp = await authenticated_client.post(
        "/api/pages",
        json={
            "workspace_id": workspace_id,
            "project_id": project_id,
            "title": "3D 页面",
            "page_content": '<template><AssetModel name="used_model" /></template>',
            "file_type": "vue",
            "status": "active",
        },
    )
    assert page_resp.status_code == 200
    page_id = page_resp.json()["id"]
    route_resp = await authenticated_client.put(
        f"/api/projects/{project_id}/routes",
        json={"routes": [{"route_type": "page", "route": "home", "order": 0, "page_id": page_id}]},
    )
    assert route_resp.status_code == 200, route_resp.text

    # 1. 预览单资源 icon、组件草稿（仅用 icon）以及引用 used_model 的项目，均不得绑定 unrelated_model。
    assert (
        await authenticated_client.post(f"/api/workspaces/{workspace_id}/assets/{plain_icon['id']}/preview-artifact")
    ).status_code == 200
    assert (
        await authenticated_client.post(
            "/api/components/preview-artifacts/from-source",
            json={
                "workspace_id": workspace_id,
                "component_name": "仅图标组件",
                "content": '<template><Icon name="plain_icon" /></template>',
                "file_type": "vue",
            },
        )
    ).status_code == 200
    assert (
        await authenticated_client.post(
            f"/api/projects/{project_id}/preview-artifacts",
            json={"entry_descriptor": {"entry_type": "route", "route": "/home"}},
        )
    ).status_code == 200

    # 先归档 unrelated_model 与 archived_first_model。
    assert (
        await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/assets/{unrelated_model['id']}/archive",
            json={"archive_reason": "准备删除"},
        )
    ).status_code == 200
    assert (
        await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/assets/{archived_first_model['id']}/archive",
            json={"archive_reason": "先归档再预览"},
        )
    ).status_code == 200

    # unrelated_model 不被任何上述预览绑定，可直接删除。
    unrelated_refs = (
        await authenticated_client.get(f"/api/workspaces/{workspace_id}/assets/{unrelated_model['id']}/references")
    ).json()
    assert unrelated_refs["active_binding_count"] == 0
    assert unrelated_refs["can_delete"] is True
    assert (
        await authenticated_client.delete(f"/api/workspaces/{workspace_id}/assets/{unrelated_model['id']}")
    ).status_code == 204

    # 2. 先归档后预览/构建/渲染：仍能建立持有并在到期前阻断删除。
    preview_resp = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{archived_first_model['id']}/preview-artifact"
    )
    assert preview_resp.status_code == 200
    async with get_session_factory()() as session:
        await AssetBindingService(session).bind_owner_model3d_assets(
            workspace_id=workspace_id,
            owner_kind=OWNER_KIND_RELEASE,
            owner_key="901",
            asset_metadata={"archived_first_model": {"render_type": "model3d", "file_hash": archived_first_model["file_hash"]}},
            expires_at=utc_now() + timedelta(minutes=30),
        )
        await AssetBindingService(session).bind_owner_model3d_assets(
            workspace_id=workspace_id,
            owner_kind=OWNER_KIND_RENDER_REQUEST,
            owner_key="902",
            asset_metadata={"archived_first_model": {"render_type": "model3d", "file_hash": archived_first_model["file_hash"]}},
            expires_at=utc_now() + timedelta(minutes=30),
        )
        await session.commit()

    held_refs = (
        await authenticated_client.get(f"/api/workspaces/{workspace_id}/assets/{archived_first_model['id']}/references")
    ).json()
    assert held_refs["active_binding_count"] == 3
    assert held_refs["can_delete"] is False
    assert {item["owner_kind"] for item in held_refs["references"] if item["kind"] == "active_binding"} == {
        "preview_artifact",
        "release",
        "render_request",
    }
    assert {item["code"] for item in held_refs["blocking_reasons"]} == {"ASSET_HELD_BY_ACTIVE_BINDING"}

    blocked_delete = await authenticated_client.delete(
        f"/api/workspaces/{workspace_id}/assets/{archived_first_model['id']}"
    )
    assert blocked_delete.status_code == 409
    assert blocked_delete.json()["code"] == "ASSET_DELETE_FORBIDDEN"

    # 过期后自动释放并允许删除，不触发外键死锁。
    async with get_session_factory()() as session:
        rows = (
            await session.scalars(
                select(AssetReferenceBinding).where(AssetReferenceBinding.asset_id == archived_first_model["id"])
            )
        ).all()
        for row in rows:
            row.expires_at = utc_now() - timedelta(seconds=10)
        await session.commit()

    expired_refs = (
        await authenticated_client.get(f"/api/workspaces/{workspace_id}/assets/{archived_first_model['id']}/references")
    ).json()
    assert expired_refs["active_binding_count"] == 0
    assert expired_refs["can_delete"] is True
    assert (
        await authenticated_client.delete(f"/api/workspaces/{workspace_id}/assets/{archived_first_model['id']}")
    ).status_code == 204


async def test_dynamic_asset_reference_preview_does_not_fail_with_409(
    authenticated_client: AsyncClient,
) -> None:
    """页面或组件存在未补充 build_extra_assets_json 的动态资源引用时，创建预览不报 409。"""

    workspace_id = await _create_workspace(authenticated_client, "动态预览放行空间")
    await _upload_model3d(authenticated_client, workspace_id, name="dyn_model", payload=_valid_glb(5.0))

    project_resp = await authenticated_client.post(
        "/api/projects",
        json={"workspace_id": workspace_id, "name": "动态引用预览项目", "status": "active"},
    )
    assert project_resp.status_code == 200
    project_id = project_resp.json()["id"]
    page_resp = await authenticated_client.post(
        "/api/pages",
        json={
            "workspace_id": workspace_id,
            "project_id": project_id,
            "title": "动态 3D 页",
            "page_content": '<script setup>const n = "dyn_model"</script><template><AssetModel :name="n" /></template>',
            "file_type": "vue",
            "status": "active",
        },
    )
    assert page_resp.status_code == 200
    page_id = page_resp.json()["id"]
    assert (
        await authenticated_client.put(
            f"/api/projects/{project_id}/routes",
            json={"routes": [{"route_type": "page", "route": "dyn", "order": 0, "page_id": page_id}]},
        )
    ).status_code == 200

    project_preview = await authenticated_client.post(
        f"/api/projects/{project_id}/preview-artifacts",
        json={"entry_descriptor": {"entry_type": "route", "route": "/dyn"}},
    )
    assert project_preview.status_code == 200

    component_preview = await authenticated_client.post(
        "/api/components/preview-artifacts/from-source",
        json={
            "workspace_id": workspace_id,
            "component_name": "动态组件",
            "content": '<script setup>const n = "dyn_model"</script><template><AssetModel :name="n" /></template>',
            "file_type": "vue",
        },
    )
    assert component_preview.status_code == 200


async def test_preview_artifact_explicit_release_and_isolation(
    authenticated_client: AsyncClient,
) -> None:
    """WP5：显式释放 preview_artifact 仅清除目标快照与对应绑定，不影响其他预览及 release/render_request。"""

    from app.core.security import hash_password
    from app.models.enums import UserRole
    from app.models.user import User
    from app.schemas.preview_size_preset import build_default_preview_size_presets
    from app.services.runtime_artifact_store import RuntimeArtifactStore

    workspace_id = await _create_workspace(authenticated_client, "预览释放隔离空间")
    model = await _upload_model3d(authenticated_client, workspace_id, name="release_target_model", payload=_valid_glb(4.0))
    assert (
        await authenticated_client.post(
            f"/api/workspaces/{workspace_id}/assets/{model['id']}/archive",
            json={"archive_reason": "测试显式释放"},
        )
    ).status_code == 200

    preview_a = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{model['id']}/preview-artifact"
    )
    preview_b = await authenticated_client.post(
        f"/api/workspaces/{workspace_id}/assets/{model['id']}/preview-artifact"
    )
    assert preview_a.status_code == 200
    assert preview_b.status_code == 200
    artifact_a = preview_a.json()["artifact_id"]
    artifact_b = preview_b.json()["artifact_id"]

    # 创建非工作空间成员用户，校验无权释放返回 403/404。
    async with get_session_factory()() as session:
        outsider = User(
            username="preview_release_outsider",
            password_hash=hash_password("Secret123!"),
            display_name="Outsider",
            role=UserRole.WORKSPACE_USER.value,
            preview_size_presets=build_default_preview_size_presets(),
        )
        session.add(outsider)
        await session.commit()

    assert (await authenticated_client.post("/api/auth/logout")).status_code == 200
    assert (
        await authenticated_client.post(
            "/api/auth/login",
            json={"username": "preview_release_outsider", "password": "Secret123!"},
        )
    ).status_code == 200
    forbidden_release = await authenticated_client.delete(f"/api/preview-artifacts/{artifact_a}")
    assert forbidden_release.status_code in {403, 404}
    assert (await authenticated_client.post("/api/auth/logout")).status_code == 200
    assert (
        await authenticated_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "Admin123456"},
        )
    ).status_code == 200

    # 释放 artifact_a：返回释放计数，删除 Redis manifest，幂等二次调用返回 0，不影响 artifact_b。
    release_a = await authenticated_client.delete(f"/api/preview-artifacts/{artifact_a}")
    assert release_a.status_code == 200, release_a.text
    assert release_a.json() == {
        "artifact_id": artifact_a,
        "released_binding_count": 1,
        "artifact_deleted": True,
    }
    assert await RuntimeArtifactStore().get_manifest(artifact_a) is None
    assert await RuntimeArtifactStore().get_manifest(artifact_b) is not None

    release_a_again = await authenticated_client.delete(f"/api/preview-artifacts/{artifact_a}")
    assert release_a_again.status_code == 200
    assert release_a_again.json() == {
        "artifact_id": artifact_a,
        "released_binding_count": 0,
        "artifact_deleted": False,
    }

    # artifact_b 仍然阻断删除。
    refs_after_a = (
        await authenticated_client.get(f"/api/workspaces/{workspace_id}/assets/{model['id']}/references")
    ).json()
    assert refs_after_a["active_binding_count"] == 1
    assert refs_after_a["can_delete"] is False

    # 写入一个同 key 名的 release 绑定，确认 DELETE /preview-artifacts/{key} 绝不误删 release 绑定。
    async with get_session_factory()() as session:
        await AssetBindingService(session).bind_owner_model3d_assets(
            workspace_id=workspace_id,
            owner_kind=OWNER_KIND_RELEASE,
            owner_key="shared_key_keep",
            asset_metadata={"release_target_model": {"render_type": "model3d", "file_hash": model["file_hash"]}},
            expires_at=utc_now() + timedelta(minutes=30),
        )
        await session.commit()

    release_non_preview = await authenticated_client.delete("/api/preview-artifacts/shared_key_keep")
    assert release_non_preview.status_code == 200
    assert release_non_preview.json()["released_binding_count"] == 0

    # 清理 release 绑定并释放 artifact_b 后，资源可正常删除。
    async with get_session_factory()() as session:
        await AssetBindingService(session).release_owner(OWNER_KIND_RELEASE, "shared_key_keep")
        await session.commit()

    release_b = await authenticated_client.delete(f"/api/preview-artifacts/{artifact_b}")
    assert release_b.status_code == 200
    assert release_b.json()["released_binding_count"] == 1

    assert (
        await authenticated_client.delete(f"/api/workspaces/{workspace_id}/assets/{model['id']}")
    ).status_code == 204
