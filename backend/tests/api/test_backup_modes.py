"""文件功能：跨 API、存储故障、隔离恢复和重装接管验证两种备份的边界。"""

import hashlib
import json
import sqlite3
from contextlib import closing
from zoneinfo import ZoneInfo

import pytest
from app.core.config import get_settings
from app.db.backup_binding import REBIND
from app.models.asset import WorkspaceAsset
from app.models.system_setting import SystemSetting
from app.models.user import User
from app.models.workspace import WorkspaceMember
from app.schemas.backup import BackupPolicy
from app.scripts.fnos_takeover import takeover
from app.services.backups.crypto import BackupError
from app.services.backups.engine import restore
from app.services.backups.objects import Source
from app.services.backups.progress import Progress
from app.services.backups.vault import expired
from cryptography.fernet import Fernet
from sqlalchemy import select

from tests.api.test_admin_backups import URL, wait
from tests.api.test_admin_backups import repo as repo  # noqa: PLC0414 - 注册共享夹具

pytestmark = pytest.mark.api
ORIGIN = {"origin": "http://nas.test"}
AUTH = {"password": "Admin123456"}


async def test_light_offline(
    repo, tmp_path, monkeypatch, authenticated_client, app_session
):
    """断开对象盘和历史凭据后，回滚保留引用，取目标当前连接且不读取原件。"""
    client = authenticated_client
    settings = get_settings()
    monkeypatch.setattr(
        settings, "object_storage_local_root", str(tmp_path / "offline")
    )
    key = "s3_secret_key"
    item = SystemSetting(key=key, category="storage", value="previous", is_secret=True)
    app_session.add(item)
    await app_session.commit()

    def offline(*args, **kwargs):
        raise AssertionError("轻量恢复点不应访问对象")

    monkeypatch.setattr(Source, "chunks", offline)
    view = await wait(client, await client.post(URL + "/snapshots?mode=lightweight"))
    assert view["jobs"][0]["status"] == "succeeded", view
    assert view["policy"]["mode"] == "independent"
    point = repo.history()[0]
    assert point.mode == "lightweight" and point.count == 0
    assert not repo.index(point)["objects"]
    item.value = "rotated"
    await app_session.commit()
    dest = tmp_path / "copy"
    restore(
        repo,
        point,
        dest,
        Progress("verify", point.id, "test"),
        None,
        storage_source=settings.database_url,
    )
    with closing(sqlite3.connect(dest / "web_presentation.db")) as conn:
        assert conn.execute("SELECT COUNT(*) FROM workspace_assets").fetchone()[0] == 2
        config = dict(conn.execute("SELECT key,value FROM system_settings"))
        assert (
            json.loads(config[key]) == "rotated" and json.loads(config[REBIND]) is True
        )
    assert not (tmp_path / "offline").exists() and not (dest / "assets").exists()


async def test_shared_restore_and_retention(repo, tmp_path, authenticated_client):
    """独立点的原件仅写新对象卷，新的轻量自动点可以淘汰独立点，手动不参与。"""
    client = authenticated_client
    await wait(client, await client.post(URL + "/snapshots"))
    point = repo.history()[0]
    assert point.mode == "independent" and not point.builds and not point.screenshots
    objects, data = tmp_path / "objects", tmp_path / "restored"
    restore(
        repo,
        point,
        data,
        Progress("verify", point.id, "test"),
        None,
        object_target=objects,
    )
    assert (objects / "assets/1/file.png").read_bytes() == b"secret-asset" * 1000
    assert not (objects / "ai_secret.key").exists() and not (data / "assets").exists()
    await wait(client, await client.post(URL + "/snapshots?mode=lightweight"))
    points = [p.model_copy(update={"automatic": True}) for p in repo.history()]
    policy = BackupPolicy(daily=1, weekly=0, monthly=0)
    assert expired(points, policy, ZoneInfo("UTC")) == {point.id}
    assert not expired(repo.history(), policy, ZoneInfo("UTC"))
    with repo.exclusive():
        repo.collect({point.id})
    assert (
        list(repo.objects.glob("*/*")) and (objects / "assets/1/file.png").is_file()
    )


async def test_history_confirmation(
    repo, tmp_path, authenticated_client, app_session, monkeypatch
):
    """未授权、原件恢复和重复确认均不能改变记录；确认后新备份保留缺失说明。"""
    client = authenticated_client
    monkeypatch.setattr(get_settings(), "cors_origins", [ORIGIN["origin"]])
    uid = await app_session.scalar(select(User.id).where(User.role == "platform_admin"))
    digest = hashlib.sha256(b"old").hexdigest()
    history = WorkspaceAsset(
        workspace_id=1,
        name="旧素材",
        file_name="old.png",
        original_name="old.png",
        file_size=3,
        file_hash=digest,
        source_asset_id=1,
        status="archived",
        history_kind="write_snapshot",
    )
    app_session.add(history)
    await app_session.commit()
    view = await wait(client, await client.post(URL + "/snapshots"))
    job = view["jobs"][0]
    assert job["status"] == "failed" and len(job["missing"]) == 1, view
    path = URL + "/jobs/" + job["id"] + "/abandon"
    payload = dict(AUTH, record=job["missing"][0])
    assert (await client.post(path, json=payload, headers=ORIGIN)).status_code == 403
    app_session.add(WorkspaceMember(workspace_id=1, user_id=uid, role="owner"))
    await app_session.commit()
    old = tmp_path / "data/assets/1/old.png"
    old.write_bytes(b"old")
    assert (await client.post(path, json=payload, headers=ORIGIN)).status_code == 409
    old.unlink()
    result = await client.post(path, json=payload, headers=ORIGIN)
    assert result.status_code == 200, result.text
    assert (await client.post(path, json=payload, headers=ORIGIN)).status_code == 409
    await wait(client, await client.post(URL + "/snapshots"))
    point = repo.history()[0]
    dest = tmp_path / "after"
    restore(repo, point, dest, Progress("verify", point.id, "test"), None)
    with closing(sqlite3.connect(dest / "web_presentation.db")) as conn:
        assert (
            conn.execute(
                "SELECT history_kind FROM workspace_assets WHERE file_name='old.png'"
            ).fetchone()[0]
            == "missing_confirmed"
        )


async def test_rebind_once(repo, authenticated_client, app_session, monkeypatch):
    """只有轻量恢复副本允许一次带管理员确认的重新接入。"""
    client = authenticated_client
    monkeypatch.setattr(get_settings(), "cors_origins", [ORIGIN["origin"]])
    path = URL + "/rebind"
    payload = dict(AUTH, driver="local")
    assert (await client.post(path, json=payload, headers=ORIGIN)).status_code == 409
    app_session.add(SystemSetting(key=REBIND, category="system", value=True))
    await app_session.commit()
    assert (await client.get(URL)).json()["can_rebind"]
    with monkeypatch.context() as patch:
        patch.setattr(get_settings(), "object_storage_local_root", str(repo.root.parent / "missing"))
        failed = await client.post(path, json=payload, headers=ORIGIN)
        assert failed.status_code == 409 and "验证失败" in failed.text
        assert (await client.get(URL)).json()["can_rebind"]
    result = await client.post(path, json=payload, headers=ORIGIN)
    assert result.status_code == 200, result.text
    assert not (await client.get(URL)).json()["can_rebind"]
    # 热更新会按基础配置重新构建设置，继续从同一受信来源验证凭据消耗。
    monkeypatch.setattr(get_settings(), "cors_origins", [ORIGIN["origin"]])
    assert (await client.post(path, json=payload, headers=ORIGIN)).status_code == 409


async def test_takeover(repo, tmp_path):
    """错误密钥不改变旧计划，授权且密钥匹配后仍需另行启用自动计划。"""
    with repo.exclusive(initialize=True):
        repo.write(
            "policy", BackupPolicy(enabled=True, mode="lightweight").model_dump()
        )
    key = tmp_path / "backup.key"
    marker = tmp_path / ".wp-takeover"
    marker.touch()
    key.write_bytes(Fernet.generate_key())
    with pytest.raises(BackupError):
        takeover(tmp_path, repo.root)
    assert marker.exists() and repo.policy().enabled
    key.write_bytes((tmp_path / "key").read_bytes())
    takeover(tmp_path, repo.root)
    assert (
        not marker.exists()
        and not repo.policy().enabled
        and repo.policy().mode == "lightweight"
    )


async def test_backup_costs(
    repo, tmp_path, authenticated_client, app_session, monkeypatch, capsys
):
    """相同样本对拍首次、复用、新大文件与轻量点的实际源读取、仓库增量和停写时间。"""
    from contextlib import contextmanager
    from time import monotonic

    client = authenticated_client
    window = client._transport.app.state.backups.window
    chunks, pause = Source.chunks, window.pause
    observed = {}

    async def counted(source, name):
        """只测线上对象读取，不把仓库校验计作源文件 I/O。"""
        async for chunk in chunks(source, name):
            observed["source"] += len(chunk)
            yield chunk

    @contextmanager
    def timed(url, check):
        """包含排空时间，测试只检查范围与复用关系，不依赖机器速度。"""
        start = monotonic()
        with pause(url, check):
            yield
        observed["pause_ms"] = round(1000 * (monotonic() - start), 1)

    monkeypatch.setattr(Source, "chunks", counted)
    monkeypatch.setattr(window, "pause", timed)
    for label, expected in [
        ("first", 12000),
        ("repeat", 0),
        ("added", 8 * 1024**2),
        ("lightweight", 0),
    ]:
        if label == "added":
            content = b"x" * expected
            (tmp_path / "data/assets/1/large.bin").write_bytes(content)
            app_session.add(
                WorkspaceAsset(
                    workspace_id=1,
                    name="新增",
                    file_name="large.bin",
                    original_name="large.bin",
                    file_size=len(content),
                    file_hash=hashlib.sha256(content).hexdigest(),
                )
            )
            await app_session.commit()
        observed["source"] = 0
        initial = repo.usage()[0]
        mode = "lightweight" if label == "lightweight" else "independent"
        result = await wait(client, await client.post(URL + "/snapshots?mode=" + mode))
        assert result["jobs"][0]["status"] == "succeeded", result
        point = repo.history()[0]
        assert observed["source"] == expected
        assert point.added_bytes == point.database_bytes + expected
        observed["stored"] = repo.usage()[0] - initial
        observed["restore_budget"] = point.logical_bytes + point.database_bytes
        with capsys.disabled():
            print("backup-metrics", label, observed)


async def test_offline_shared_volume(repo, tmp_path, authenticated_client, monkeypatch):
    """断开或错挂对象卷不能生成放弃建议、创建替代目录或阻断轻量备份。"""
    client = authenticated_client
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / ".wp-ready").write_text("different")
    monkeypatch.setattr(get_settings(), "object_storage_local_root", str(shared))
    monkeypatch.setenv("WP_OBJECT_MARKER", "expected")
    result = await wait(client, await client.post(URL + "/snapshots"))
    assert not result["jobs"][0]["missing"] and result["jobs"][0]["status"] == "failed"
    assert not (shared / "assets").exists() and not result["maintenance"]
    result = await wait(client, await client.post(URL + "/snapshots?mode=lightweight"))
    assert result["jobs"][0]["status"] == "succeeded"


async def test_ai_history(
    repo, tmp_path, authenticated_client, app_session, monkeypatch
):
    """仅已归档或终态图片可以确认放弃，待发送的原件仍强制备份。"""
    from app.models.ai_agent_attachment import AiAgentImageAttachment

    client = authenticated_client
    monkeypatch.setattr(get_settings(), "cors_origins", [ORIGIN["origin"]])
    uid = await app_session.scalar(select(User.id).where(User.role == "platform_admin"))
    app_session.add(WorkspaceMember(workspace_id=1, user_id=uid, role="owner"))
    key = "ai-agent-attachments/1/lost.png"
    props = {
        "workspace_id": 1,
        "session_id": "session",
        "user_id": uid,
        "storage_key": key,
        "original_name": "old.png",
        "content_type": "image/png",
        "file_size": 3,
        "sha256": hashlib.sha256(b"old").hexdigest(),
    }
    old = AiAgentImageAttachment(**props, status="archived")
    app_session.add_all([old, AiAgentImageAttachment(**props, status="active")])
    await app_session.commit()
    first = await wait(client, await client.post(URL + "/snapshots"))
    job = first["jobs"][0]
    assert len(job["missing"]) == 1 and job["missing"][0]["record_id"] == old.id
    path = URL + "/jobs/" + job["id"] + "/abandon"
    assert (
        await client.post(
            path, json=dict(AUTH, record=job["missing"][0]), headers=ORIGIN
        )
    ).status_code == 200
    second = await wait(client, await client.post(URL + "/snapshots"))
    assert second["jobs"][0]["status"] == "failed" and not second["jobs"][0]["missing"]
    file = tmp_path / "data" / key
    file.parent.mkdir(parents=True)
    file.write_bytes(b"old")
    final = await wait(client, await client.post(URL + "/snapshots"))
    assert final["snapshots"][0]["count"] == 2


async def test_regular_work_offline(authenticated_client, tmp_path, monkeypatch):
    """对象卷无法访问时，登录、项目浏览和页面源码提交均不创建或读取对象卷。"""
    client = authenticated_client
    volume = tmp_path / "offline"
    monkeypatch.setattr(get_settings(), "object_storage_local_root", str(volume))
    monkeypatch.setenv("WP_OBJECT_MARKER", "expected")
    auth = await client.post(
        "/api/auth/login", json={"username": "admin", "password": "Admin123456"}
    )
    assert auth.status_code == 200
    workspace = await client.post(
        "/api/workspaces", json={"name": "离线验证", "status": "active"}
    )
    wid = workspace.json()["id"]
    project = await client.post(
        "/api/projects", json={"workspace_id": wid, "name": "项目", "status": "active"}
    )
    pid = project.json()["id"]
    assert (await client.get(f"/api/projects/{pid}")).status_code == 200
    page = await client.post(
        "/api/pages",
        json={
            "workspace_id": wid,
            "project_id": pid,
            "page_content": "<template><div>初稿</div></template>",
            "file_type": "vue",
            "title": "测试",
            "status": "active",
        },
    )
    result = await client.patch(
        f"/api/pages/{page.json()['id']}",
        json={
            "page_content": "<template><div>修订</div></template>",
            "file_type": "vue",
            "change_note": "更新",
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["current_version_no"] == 2 and not volume.exists()


async def test_manifest_loss_and_reuse(repo, authenticated_client):
    """另有完整回滚点时也不能把丢失清单的密文当孤儿，重新引用时取消排队。"""
    client = authenticated_client
    await wait(client, await client.post(URL + "/snapshots"))
    point = repo.history()[0]
    blob = next(repo.objects.glob("*/*"))
    await wait(client, await client.post(URL + "/snapshots?mode=lightweight"))
    meta = repo.snapshots / f"{point.id}.meta"
    original = meta.read_bytes()
    meta.unlink()
    with repo.exclusive(), pytest.raises(BackupError, match="不完整"):
        repo.collect(set())
    assert blob.is_file()
    meta.write_bytes(original)
    with repo.exclusive():
        repo.collect({point.id})
    assert blob.name in repo.read("pending-gc")
    await wait(client, await client.post(URL + "/snapshots"))
    assert not repo.read("pending-gc") and blob.exists()


async def test_fnos_readonly_verification(repo, authenticated_client, tmp_path):
    """真实密钥验证拒绝错误密钥、错挂目录和残缺恢复点。"""
    from app.scripts.fnos_verify import verify

    marker = repo.root / ".wp-repository"
    marker.write_text("a" * 32)
    key = tmp_path / "key"
    client = authenticated_client
    await wait(client, await client.post(URL + "/snapshots?mode=lightweight"))
    assert verify(repo.root, key, marker.read_text()) == "lightweight"
    await wait(client, await client.post(URL + "/snapshots"))
    assert verify(repo.root, key, marker.read_text()) == "independent"
    bad = tmp_path / "bad.key"
    bad.write_bytes(Fernet.generate_key())
    with pytest.raises(BackupError):
        verify(repo.root, bad, marker.read_text())
    with pytest.raises(BackupError):
        verify(repo.root, key, "b" * 32)
    next(repo.snapshots.glob("*.index")).unlink()
    with pytest.raises(BackupError, match="不完整"):
        verify(repo.root, key, marker.read_text())


async def test_restore_sync_failure(repo, authenticated_client, tmp_path, monkeypatch):
    """落盘失败时不得发布数据库和对象目标目录。"""
    from app.services.backups import durability

    await wait(authenticated_client, await authenticated_client.post(URL + "/snapshots"))
    point = repo.history()[0]
    data, objects = tmp_path / "new", tmp_path / "shared"

    def fail(_):
        """模拟文件系统同步失败。"""
        raise OSError("EIO")

    monkeypatch.setattr(durability, "sync_dir", fail)
    with pytest.raises(OSError, match="EIO"):
        restore(repo, point, data, Progress("verify", point.id, "test"), None, object_target=objects)
    assert not data.exists() and not objects.exists() and repo.summary(point.id) == point


@pytest.mark.parametrize("choose", [False, True])
async def test_light_takeover_binding(repo, authenticated_client, tmp_path, monkeypatch, choose):
    """本仓旧轻量点可明确重接已登记的对象版本。默认选择在旧盘离线时仍然有效。"""
    from app.scripts import lite_supervisor
    from app.services.backups import historical, lite

    from tests.api.test_backup_transfer import ROOT, settled

    old, new, version = (letter * 32 for letter in "abc")
    client = authenticated_client
    settings = get_settings()
    root = settings.page_screenshot_local_root_path
    ledger = tmp_path / "ledger"
    shared = tmp_path / "shared"
    ledger.mkdir()
    original = shared / old
    files = lite.directory(original, version)
    files.mkdir(parents=True)
    (original / ".wp-ready").write_text(old)
    (files / ".wp-ready").write_text(version)
    stat = original.stat()
    (ledger / f"objects-{old}").write_text(f"{stat.st_dev}:{stat.st_ino}")
    (ledger / f"owner-{old}").write_text(old)
    monkeypatch.setattr(historical, "LEDGER", ledger)
    monkeypatch.setattr(settings, "cors_origins", list(ORIGIN.values()))
    monkeypatch.setenv("WP_FNOS_INSTANCE", old)
    (repo.root / ".wp-repository").write_text(old)
    monkeypatch.setenv("WP_FNOS_REPOSITORY", old)
    monkeypatch.setenv("WP_LITE_OBJECT_VERSION", version)
    await wait(client, await client.post(URL + "/snapshots?mode=lightweight"))
    point = repo.history()[0]
    binding = repo.index(point)["local_binding"]
    assert not historical.registered(binding, new)
    assert not historical.registered(dict(binding, instance="../outside"), old)
    monkeypatch.setenv("WP_FNOS_INSTANCE", new)
    monkeypatch.setenv("WP_LITE_VOLUME", str(root))
    monkeypatch.setenv("WP_LITE_OBJECT_VERSION", "")
    monkeypatch.setenv("WP_LITE_OBJECT_BASE", str(shared / new))
    monkeypatch.setenv("OBJECT_STORAGE_LOCAL_ROOT", str(shared / new))
    monkeypatch.setenv("WP_OBJECT_MARKER", new)
    monkeypatch.setattr(lite, "supported", lambda *a, **kw: True)
    if not choose:
        original.rename(shared / "offline")
    created = await client.post(ROOT, json={"snapshot_id": point.id})
    path = ROOT + "/" + created.json()["id"]
    await client.post(path + "/preflight", json={})
    status = await settled(client, path, "checked")
    assert old[:8] in status["historical_target"] and not status["use_historical"]
    payload = dict(AUTH, confirmation=status["confirmation"], use_historical=choose)
    assert (await client.post(path + "/execute", headers=ORIGIN, json=payload)).status_code == 202
    ready = await settled(client, path, "ready")
    assert ready["use_historical"] is choose
    env = lite_supervisor.environment(root, ready["id"], True)
    assert env["OBJECT_STORAGE_LOCAL_ROOT"] == str(files if choose else shared / new)
    assert env["WP_OBJECT_MARKER"] == (version if choose else new)
    if choose:
        (files / ".wp-ready").write_text("stranger")
        with pytest.raises(BackupError):
            lite_supervisor.environment(root, ready["id"], True)
    await client.post(path + "/cancel")


async def test_restore_commit_keeps_replaced_directory(repo, authenticated_client, tmp_path, monkeypatch):
    """对象目录已发布后发生同名替换，私有卷提交失败不可按路径回删。"""
    from pathlib import Path

    await wait(authenticated_client, await authenticated_client.post(URL + "/snapshots"))
    point = repo.history()[0]
    data, shared = tmp_path / "new", tmp_path / "objects"
    original = tmp_path / "original"
    rename = Path.rename

    def interrupted(path, destination):
        """模拟共享卷重挂或管理员替换目录后私有卷报错。"""
        if destination == data:
            rename(shared, original)
            shared.mkdir()
            (shared / "other").write_bytes(b"untouched")
            raise OSError("EIO")
        return rename(path, destination)

    monkeypatch.setattr(Path, "rename", interrupted)
    with pytest.raises(OSError, match="EIO"):
        restore(repo, point, data, Progress("verify", point.id, "test"), None, object_target=shared)
    assert not data.exists() and (shared / "other").read_bytes() == b"untouched"
    assert (original / "assets/1/file.png").is_file()
