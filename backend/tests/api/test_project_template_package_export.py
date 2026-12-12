"""文件功能：验证项目模板包导出接口写入的模板 metadata 字段来源。"""

from __future__ import annotations

import io
import json
import zipfile

from httpx import AsyncClient

from app.services.capture_viewport_resolver import CaptureViewport
from app.services.page_preview_service import PagePreviewResult


async def test_project_template_export_should_use_current_user_and_skip_missing_project_metadata(
    authenticated_client: AsyncClient,
) -> None:
    """导出的 template metadata 应使用当前用户显示名，并排除项目没有维护的字段。"""

    workspace_response = await authenticated_client.post(
        "/api/workspaces",
        json={"name": "模板导出工作空间", "status": "active"},
    )
    assert workspace_response.status_code == 200
    workspace_id = workspace_response.json()["id"]

    project_response = await authenticated_client.post(
        "/api/projects",
        json={
            "workspace_id": workspace_id,
            "name": "模板导出项目",
            "description": "项目描述",
            "status": "active",
        },
    )
    assert project_response.status_code == 200
    project_id = project_response.json()["id"]

    page_response = await authenticated_client.post(
        "/api/pages",
        json={
            "workspace_id": workspace_id,
            "project_id": project_id,
            "title": "封面",
            "status": "active",
            "file_type": "vue",
            "page_content": "<template><main>封面</main></template>",
        },
    )
    assert page_response.status_code == 200

    export_response = await authenticated_client.post(
        f"/api/projects/{project_id}/template-package/export",
        json={
            "metadata": {
                "slug": "export-demo",
                "name": "导出演示模板",
                "summary": "摘要",
                "description": "说明",
            },
            "refresh_screenshots": False,
        },
    )
    assert export_response.status_code == 200

    with zipfile.ZipFile(io.BytesIO(export_response.content)) as archive:
        metadata = json.loads(archive.read("metadata/template.json").decode("utf-8"))

    assert metadata["slug"] == "export-demo"
    assert metadata["name"] == "导出演示模板"
    assert metadata["author"] == "平台系统管理员"
    assert not {
        "language",
        "license",
        "content_types",
        "style_keywords",
        "category",
        "tags",
    }.intersection(metadata)


async def test_project_template_export_should_wait_for_missing_page_screenshot(
    authenticated_client: AsyncClient,
    monkeypatch,
) -> None:
    """页面缺少截图时，导出应等待队列生成真实截图后再构建模板包。"""

    workspace_response = await authenticated_client.post(
        "/api/workspaces",
        json={"name": "等待截图工作空间", "status": "active"},
    )
    assert workspace_response.status_code == 200
    workspace_id = workspace_response.json()["id"]
    project_response = await authenticated_client.post(
        "/api/projects",
        json={
            "workspace_id": workspace_id,
            "name": "等待截图项目",
            "status": "active",
        },
    )
    assert project_response.status_code == 200
    project_id = project_response.json()["id"]
    page_response = await authenticated_client.post(
        "/api/pages",
        json={
            "workspace_id": workspace_id,
            "project_id": project_id,
            "title": "待截图封面",
            "status": "active",
            "file_type": "vue",
            "page_content": "<template><main>待截图封面</main></template>",
        },
    )
    assert page_response.status_code == 200
    page = page_response.json()
    screenshot_content = b"template-export-real-screenshot"
    stored_objects: dict[str, bytes] = {}

    async def fake_create_page_preview(  # noqa: ANN001, ARG001
        self,
        target_page,
        user_id,
        *,
        asset_delivery_mode="public",
        asset_base_url_override=None,
    ) -> PagePreviewResult:
        """返回无需真实 Runtime 服务的截图预览地址。"""

        return PagePreviewResult(
            file_path=f"src/views/{target_page.code}.vue",
            preview_url=f"http://runtime.local/__preview?ticket=template-export-{target_page.id}",
        )

    async def fake_capture_preview(  # noqa: ARG001
        self,
        preview_url: str,
        viewport: CaptureViewport,
        *,
        extra_http_headers=None,  # noqa: ANN001
        **kwargs,  # noqa: ARG001
    ) -> bytes:
        """返回可与占位 PNG 区分的截图内容。"""

        return screenshot_content

    async def fake_put_object(  # noqa: ANN001, ARG001
        self,
        storage_key: str,
        content: bytes,
        content_type: str | None = None,
        *,
        bucket_name: str | None = None,
    ) -> str:
        """在内存中保存截图对象，供导出阶段再次读取。"""

        stored_objects[storage_key] = content
        return storage_key

    async def fake_read_object(  # noqa: ANN001, ARG001
        self,
        storage_key: str,
        *,
        bucket_name: str | None = None,
    ) -> bytes:
        """读取测试内存中的截图对象。"""

        return stored_objects[storage_key]

    monkeypatch.setattr(
        "app.services.page_screenshot_service.PagePreviewService.create_page_preview",
        fake_create_page_preview,
    )
    monkeypatch.setattr(
        "app.services.page_screenshot_service.BrowserCaptureService.capture_preview",
        fake_capture_preview,
    )
    monkeypatch.setattr(
        "app.services.object_storage_service.ObjectStorageService.put_object",
        fake_put_object,
    )
    monkeypatch.setattr(
        "app.services.object_storage_service.ObjectStorageService.read_object",
        fake_read_object,
    )

    export_response = await authenticated_client.post(
        f"/api/projects/{project_id}/template-package/export",
        json={"screenshot_mode": "all", "refresh_screenshots": True},
    )
    assert export_response.status_code == 200

    with zipfile.ZipFile(io.BytesIO(export_response.content)) as archive:
        assert archive.read(f"screenshots/pages/{page['code']}.png") == screenshot_content
        assert archive.read("screenshots/cover.png") == screenshot_content


async def test_project_template_export_should_exclude_screenshots_by_default_and_remain_importable(
    authenticated_client: AsyncClient,
    monkeypatch,
) -> None:
    """默认 screenshot_mode=none 导出应跳过截图捕获与打包，且产出的包可正常预检和导入。"""

    source_workspace_id = await _create_workspace(authenticated_client, "默认无截图源空间")
    target_workspace_id = await _create_workspace(authenticated_client, "默认无截图目标空间")
    project_id = await _create_project(authenticated_client, source_workspace_id, "无截图模板项目")
    await _create_page(authenticated_client, source_workspace_id, project_id, "第一页")
    await _create_page(authenticated_client, source_workspace_id, project_id, "第二页")

    capture_calls = 0

    async def fail_if_capture_called(*args, **kwargs):  # noqa: ANN002, ANN003, ARG001
        """默认不导出截图时不应触发任何浏览器截图。"""

        nonlocal capture_calls
        capture_calls += 1
        raise AssertionError("screenshot_mode=none 不应触发截图捕获")

    monkeypatch.setattr(
        "app.services.page_screenshot_service.BrowserCaptureService.capture_preview",
        fail_if_capture_called,
    )

    export_response = await authenticated_client.post(
        f"/api/projects/{project_id}/template-package/export",
        json={"metadata": {"slug": "no-shots", "name": "无截图模板"}},
    )
    assert export_response.status_code == 200, export_response.text
    assert capture_calls == 0

    with zipfile.ZipFile(io.BytesIO(export_response.content)) as archive:
        names = archive.namelist()
        assert not any(name.startswith("screenshots/") for name in names)
        screenshots_json = json.loads(archive.read("metadata/screenshots.json").decode("utf-8"))
        assert screenshots_json == {"cover": None, "pages": []}

    validate_response = await authenticated_client.post(
        f"/api/workspaces/{target_workspace_id}/template-packages/import/validate",
        files={"archive": ("no-shots.wptemplate.zip", export_response.content, "application/zip")},
    )
    assert validate_response.status_code == 200, validate_response.text
    validation = validate_response.json()
    assert validation["valid"] is True, validation["errors"]
    assert validation["screenshots"] == {"cover": None, "pages": []}

    import_response = await authenticated_client.post(
        f"/api/workspaces/{target_workspace_id}/template-packages/import",
        files={"archive": ("no-shots.wptemplate.zip", export_response.content, "application/zip")},
    )
    assert import_response.status_code == 200, import_response.text
    assert len(import_response.json()["page_ids"]) == 2


async def test_project_template_export_cover_mode_should_only_capture_and_pack_cover_page(
    authenticated_client: AsyncClient,
    monkeypatch,
) -> None:
    """cover 模式应只刷新并打包封面页 1 张截图，不包含其余页面截图。"""

    workspace_id = await _create_workspace(authenticated_client, "仅封面导出空间")
    project_id = await _create_project(authenticated_client, workspace_id, "仅封面导出项目")
    cover_page = await _create_page(authenticated_client, workspace_id, project_id, "封面页")
    second_page = await _create_page(authenticated_client, workspace_id, project_id, "正文页")

    captured_urls: list[str] = []
    stored_objects: dict[str, bytes] = {}

    async def fake_create_page_preview(  # noqa: ANN001, ARG001
        self,
        target_page,
        user_id,
        *,
        asset_delivery_mode="public",
        asset_base_url_override=None,
    ) -> PagePreviewResult:
        """返回带页面 ID 的伪预览地址，用于断言实际捕获的目标页面。"""

        return PagePreviewResult(
            file_path=f"src/views/{target_page.code}.vue",
            preview_url=f"http://runtime.local/__preview?page_id={target_page.id}",
        )

    async def fake_capture_preview(  # noqa: ARG001
        self,
        preview_url: str,
        viewport: CaptureViewport,
        *,
        extra_http_headers=None,  # noqa: ANN001
        **kwargs,  # noqa: ARG001
    ) -> bytes:
        """记录被捕获的预览地址并返回固定 PNG 字节。"""

        captured_urls.append(preview_url)
        return b"cover-only-png"

    async def fake_put_object(  # noqa: ANN001, ARG001
        self,
        storage_key: str,
        content: bytes,
        content_type: str | None = None,
        *,
        bucket_name: str | None = None,
    ) -> str:
        """在内存中存储封面截图。"""

        stored_objects[storage_key] = content
        return storage_key

    async def fake_read_object(  # noqa: ANN001, ARG001
        self,
        storage_key: str,
        *,
        bucket_name: str | None = None,
    ) -> bytes:
        """读取内存中的封面截图。"""

        return stored_objects[storage_key]

    monkeypatch.setattr(
        "app.services.page_screenshot_service.PagePreviewService.create_page_preview",
        fake_create_page_preview,
    )
    monkeypatch.setattr(
        "app.services.page_screenshot_service.BrowserCaptureService.capture_preview",
        fake_capture_preview,
    )
    monkeypatch.setattr(
        "app.services.object_storage_service.ObjectStorageService.put_object",
        fake_put_object,
    )
    monkeypatch.setattr(
        "app.services.object_storage_service.ObjectStorageService.read_object",
        fake_read_object,
    )

    export_response = await authenticated_client.post(
        f"/api/projects/{project_id}/template-package/export",
        json={
            "cover_page_id": cover_page["id"],
            "screenshot_mode": "cover",
            "refresh_screenshots": True,
        },
    )
    assert export_response.status_code == 200, export_response.text
    assert captured_urls == [f"http://runtime.local/__preview?page_id={cover_page['id']}"]

    with zipfile.ZipFile(io.BytesIO(export_response.content)) as archive:
        names = archive.namelist()
        assert "screenshots/cover.png" in names
        assert not any(name.startswith("screenshots/pages/") for name in names)
        assert archive.read("screenshots/cover.png") == b"cover-only-png"
        screenshots_json = json.loads(archive.read("metadata/screenshots.json").decode("utf-8"))
        assert screenshots_json["cover"]["path"] == "screenshots/cover.png"
        assert screenshots_json["cover"]["source_page_code"] == cover_page["code"]
        assert screenshots_json["pages"] == []
        assert second_page["code"] not in json.dumps(screenshots_json)


async def _create_workspace(client: AsyncClient, name: str) -> int:
    """创建测试工作空间并返回 ID。"""

    response = await client.post("/api/workspaces", json={"name": name, "status": "active"})
    assert response.status_code == 200
    return int(response.json()["id"])


async def _create_project(client: AsyncClient, workspace_id: int, name: str) -> int:
    """创建测试项目并返回 ID。"""

    response = await client.post(
        "/api/projects",
        json={"workspace_id": workspace_id, "name": name, "status": "active"},
    )
    assert response.status_code == 200
    return int(response.json()["id"])


async def _create_page(client: AsyncClient, workspace_id: int, project_id: int, title: str) -> dict:
    """创建测试页面并返回响应 JSON。"""

    response = await client.post(
        "/api/pages",
        json={
            "workspace_id": workspace_id,
            "project_id": project_id,
            "title": title,
            "status": "active",
            "file_type": "vue",
            "page_content": f"<template><main>{title}</main></template>",
        },
    )
    assert response.status_code == 200
    return response.json()
