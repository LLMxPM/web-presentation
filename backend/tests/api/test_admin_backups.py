"""文件功能：验证备份管理权限、恢复、去重、取消、篡改拒绝和定时清理。"""

import asyncio
import hashlib
import os
import sqlite3
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from alembic.script import ScriptDirectory
from app.core.config import get_settings
from app.core.time_utils import utc_now
from app.models.asset import WorkspaceAsset
from app.models.workspace import Workspace
from app.schemas.backup import BackupPolicy
from app.services.backups.crypto import BackupError
from app.services.backups.engine import restore
from app.services.backups.manager import schedule
from app.services.backups.progress import Progress
from app.services.backups.vault import Vault, expired, safe_name
from cryptography.fernet import Fernet
from sqlalchemy import text

pytestmark = pytest.mark.api
URL = "/api/admin/backups"


@pytest.fixture
async def repo(authenticated_client, app_session, tmp_path, monkeypatch):
    """独立文件库种入当前迁移头与已归档资源，绝不指向开发实例。"""
    settings = get_settings()
    data = tmp_path / "data"
    root = tmp_path / "backup"
    root.mkdir()
    key = tmp_path / "key"
    key.write_bytes(Fernet.generate_key())
    for attr, val in (
        ("backup_root", root),
        ("backup_key_file", key),
        ("page_screenshot_local_root", data),
        ("asset_storage_driver", "local"),
        ("runtime_rsa_private_key", ""),
        ("runtime_rsa_private_key_file", ""),
        ("render_service_credential_file", ""),
        ("runtime_build_worker_credential_file", ""),
    ):
        monkeypatch.setattr(settings, attr, str(val))
    monkeypatch.setattr(settings, "backend_multi_instance", False)
    rev = ScriptDirectory(str(Path(__file__).resolve().parents[2] / "migrations")).get_current_head()
    await app_session.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(128))"))
    await app_session.execute(text("INSERT INTO alembic_version VALUES (:v)"), {"v": rev})
    app_session.add(Workspace(id=1, name="恢复演练", code="drill"))
    await app_session.flush()
    content = b"secret-asset" * 1000
    path = data / "assets/1/file.png"
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    for name in ("current", "previous"):
        app_session.add(
            WorkspaceAsset(
                workspace_id=1,
                name=name,
                file_name=path.name,
                original_name=name,
                status="archived",
                file_size=len(content),
                file_hash=hashlib.sha256(content).hexdigest(),
            )
        )
    await app_session.commit()
    return Vault.configured(settings)


async def wait(client, response):
    """通过公开接口等到当前任务终态，避免测试结束后遗留线程。"""
    assert response.status_code == 202, response.text
    for _ in range(250):
        result = (await client.get(URL)).json()
        assert result["available"] or result["state"] == "key_pending", result
        if result["jobs"] and result["jobs"][0]["status"] != "running":
            assert result["jobs"][0]["id"] == response.json()["id"]
            return result
        await asyncio.sleep(0.04)
    raise AssertionError("任务超时")


@pytest.fixture
def managed(repo, monkeypatch):
    """保留已准备好的源库和空卷，移除外部密钥配置。"""
    settings = get_settings()
    monkeypatch.setattr(settings, "backup_key_file", "")
    monkeypatch.setattr(settings, "cors_origins", ["https://wp.test", "http://nas.test"])
    return settings.page_screenshot_local_root_path / "backup.key"


async def test_recheck_dump_client(managed, authenticated_client, monkeypatch):
    """同一设置批次先缺工具后修复，复检不创建任务、不启用计划，轮询不执行子进程。"""
    from contextlib import nullcontext
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.db import backup

    client = authenticated_client
    setup = (await client.post(URL + "/initialize")).json()
    monkeypatch.setattr(get_settings(), "database_url", "postgresql://localhost/example")
    server = SimpleNamespace(info=SimpleNamespace(server_version=160015))
    monkeypatch.setattr(backup, "connect", lambda url: nullcontext(server))
    probe = Mock(side_effect=[
        FileNotFoundError("private-path"),
        b"pg_dump (PostgreSQL) 15.9\n",
        b"unknown private-path",
        b"pg_dump (PostgreSQL) 16.16 (Debian)\n",
    ])
    monkeypatch.setattr(backup.subprocess, "check_output", probe)
    await client.get(URL)
    probe.assert_not_called()
    for reason in ("找不到 pg_dump", "版本过低", "无法识别"):
        response = await client.post(URL + "/check")
        assert response.status_code == 409 and reason in response.text
        assert "private-path" not in response.text
    result = (await client.post(URL + "/check")).json()
    assert "pg_dump 16.16" in result["notice"]
    assert result["setup_id"] == setup["setup_id"] and result["state"] == "key_pending"
    assert not result["jobs"] and not result["policy"]["enabled"]
    assert probe.call_args.args[0] == [backup._pg_executable("pg_dump", 160015), "--version"]


@pytest.mark.parametrize("automatic", [True, False])
async def test_setup_and_enable(managed, repo, authenticated_client, automatic):
    """概览不写盘，首次密钥只能在受信来源二次认证后下载，启用成功后封闭。"""
    client = authenticated_client
    assert (await client.get(URL)).json()["state"] == "not_initialized"
    assert not list(repo.root.iterdir())
    with Vault.lock(repo.root):
        assert (await client.post(URL + "/check")).status_code == 409
    assert (await client.post(URL + "/check")).json()["free_bytes"] > 0
    assert not managed.exists()
    setup = (await client.post(URL + "/initialize")).json()
    assert setup["state"] == "key_pending" and not setup["available"]
    assert (await client.post(URL + "/initialize")).json()["setup_id"] == setup["setup_id"]
    assert (await client.post(URL + "/snapshots")).status_code == 409
    assert (await client.put(URL + "/policy", json={"enabled": True})).status_code == 409
    url = URL + "/recovery-key/download"
    login = {"password": "Admin123456"}
    headers = {"origin": "https://wp.test"}
    assert (await client.post(url, json=login, headers={"origin": "http://nas.test"})).content == managed.read_bytes()
    for origin in ("", "http://unknown.test"):
        assert (await client.post(url, json=login, headers={"origin": origin})).status_code == 403
    assert (await client.post(url, json={"password": "wrong"}, headers=headers)).status_code == 403
    response = await client.post(url, json=login, headers=headers)
    assert response.headers["cache-control"] == "no-store"
    assert response.content == managed.read_bytes() and response.content.decode() not in str(setup)
    payload = {"setup_id": setup["setup_id"], "policy": {"enabled": automatic, "time": "00:00", "builds": False}}
    assert (await client.post(URL + "/enable", json={**payload, "key_saved": False})).status_code == 409
    payload["key_saved"] = True
    result = await wait(client, await client.post(URL + "/enable", json=payload))
    assert result["state"] == "ready" and result["jobs"][0]["status"] == "succeeded", result
    assert bool(result["next_run"]) == automatic
    assert not result["snapshots"][0]["builds"]
    assert (await client.post(URL + "/enable", json=payload)).status_code == 409
    assert (await client.post(url, json=login, headers=headers)).status_code == 409
    assert Vault.configured(get_settings()).policy().enabled == automatic


async def test_failed_setup_retry(managed, repo, authenticated_client, app_session):
    """迁移版本不匹配不发布也不开计划，修正后原密钥可重试。"""
    client = authenticated_client
    setup = (await client.post(URL + "/initialize")).json()
    key = managed.read_bytes()
    payload = {"setup_id": setup["setup_id"], "policy": {"enabled": True}, "key_saved": True}
    rev = await app_session.scalar(text("SELECT version_num FROM alembic_version"))
    await app_session.execute(text("UPDATE alembic_version SET version_num='old'"))
    await app_session.commit()
    result = await wait(client, await client.post(URL + "/enable", json=payload))
    assert result["state"] == "key_pending" and result["jobs"][0]["status"] == "failed"
    assert not result["snapshots"] and not result["next_run"] and not (repo.root / "policy").exists()
    await app_session.execute(text("UPDATE alembic_version SET version_num=:v"), {"v": rev})
    await app_session.commit()
    result = await wait(client, await client.post(URL + "/enable", json=payload))
    assert result["available"] and managed.read_bytes() == key


async def test_lost_key_no_overwrite(managed, repo, authenticated_client):
    """已有仓库不能重生成密钥，保留已有密钥时不能对错误挂载初始化。"""
    client = authenticated_client
    managed.write_bytes(Fernet.generate_key())
    assert (await client.post(URL + "/initialize")).status_code == 409
    managed.unlink()
    assert (await client.post(URL + "/initialize")).is_success
    managed.unlink()
    assert (await client.get(URL)).json()["state"] == "key_mismatch"
    assert (await client.post(URL + "/initialize")).status_code == 409
    assert not managed.exists()
    managed.write_bytes(Fernet.generate_key())
    assert (await client.get(URL)).json()["state"] == "key_mismatch"
    assert (await client.post(URL + "/initialize")).status_code == 409


async def test_default_volume_and_cancel(managed, repo, authenticated_client, monkeypatch):
    """无任何环境变量时通过预挂载路径启用，取消后不可留下自动计划。"""
    from app.services.backups import vault

    monkeypatch.setattr(vault, "DEFAULT_BACKUP_ROOT", repo.root)
    monkeypatch.setattr(get_settings(), "backup_root", "")
    client = authenticated_client
    manager = client._transport.app.state.backups
    setup = (await client.post(URL + "/initialize")).json()
    payload = {"setup_id": setup["setup_id"], "policy": {"enabled": True}, "key_saved": True}
    manager.window.active = 1
    try:
        response = await client.post(URL + "/enable", json=payload)
        assert response.status_code == 202
        assert (await client.post(URL + "/enable", json=payload)).status_code == 409
        assert (await client.post(URL + "/jobs/" + response.json()["id"] + "/cancel")).is_success
        result = await wait(client, response)
        assert result["jobs"][0]["status"] == "cancelled"
        assert result["state"] == "key_pending" and not result["next_run"] and not result["snapshots"]
    finally:
        manager.window.active = 0
        await manager.shutdown()
    result = await wait(client, await client.post(URL + "/enable", json=payload))
    assert result["available"] and result["next_run"]


async def test_setup_storage_errors(managed, repo, authenticated_client, monkeypatch):
    """拒绝未知目录，密钥生成后仓库写失败可重试且不覆盖原文件。"""
    client = authenticated_client
    existing = repo.root / "unknown"
    existing.write_bytes(b"present")
    assert (await client.post(URL + "/initialize")).status_code == 409
    assert list(repo.root.iterdir()) == [existing]
    existing.unlink()
    write = Vault.write

    def reject_identity(self, name, value):
        """模拟密钥与设置标记已写入后空间不足。"""
        if name == "identity":
            raise OSError("test")
        write(self, name, value)

    with monkeypatch.context() as patch:
        patch.setattr(Vault, "write", reject_identity)
        assert (await client.post(URL + "/initialize")).status_code == 503
    assert not managed.exists() and not (repo.root / "setup").exists()
    assert (await client.post(URL + "/initialize")).json()["state"] == "key_pending"


async def test_admin_backup_recovery(repo, authenticated_client, tmp_path):
    """两个时间点共享文件，删首份后仍可恢复，损坏密文和错误密钥不能通过校验。"""
    client = authenticated_client
    policy = BackupPolicy(screenshots=False, builds=False)
    assert (await client.put(URL + "/policy", json=policy.model_dump())).status_code == 200
    assert (await client.put(URL + "/policy", json={"time": "24:00"})).status_code == 422
    result = await wait(client, await client.post(URL + "/snapshots"))
    assert result["jobs"][0]["status"] == "succeeded", result
    first = result["snapshots"][0]["id"]
    result = await wait(client, await client.post(URL + "/snapshots"))
    second = result["snapshots"][0]["id"]
    assert first != second and result["snapshots"][0]["added_bytes"] == result["snapshots"][0]["database_bytes"]
    assert len(list(repo.objects.glob("*/*"))) == 1
    result = await wait(client, await client.delete(f"{URL}/snapshots/{first}"))
    assert len(result["snapshots"]) == 1
    item = repo.summary(second)
    progress = Progress("verify", second, "test")
    root = tmp_path / "restored"
    restore(repo, item, root, progress, None)
    assert (root / "assets/1/file.png").read_bytes() == b"secret-asset" * 1000
    assert (root / "ai_secret.key").read_text() == get_settings().ai_secret_encryption_key
    with sqlite3.connect(root / "web_presentation.db") as conn:
        assert conn.execute("SELECT name FROM workspaces").fetchone()[0] == "恢复演练"
        assert not conn.execute("SELECT 1 FROM user_sessions").fetchone()
    with pytest.raises(BackupError):
        restore(repo, item, root, progress, None)
    wrong = tmp_path / "wrong.key"
    wrong.write_bytes(Fernet.generate_key())
    with pytest.raises(BackupError):
        Vault(repo.root, wrong)
    blob = next(repo.objects.glob("*/*"))
    assert b"secret-asset" not in blob.read_bytes()
    blob.write_bytes(blob.read_bytes()[:-1])
    result = await wait(client, await client.post(f"{URL}/snapshots/{second}/verify"))
    assert result["jobs"][0]["status"] == "failed"
    assert not result["maintenance"]


async def test_missing_and_cancel(repo, authenticated_client, tmp_path):
    """缺失源文件不发布；维护窗口内取消后允许重新写入。"""
    client = authenticated_client
    (tmp_path / "data/assets/1/file.png").unlink()
    result = await wait(client, await client.post(URL + "/snapshots"))
    assert result["jobs"][0]["status"] == "failed" and not result["snapshots"]
    assert not result["maintenance"]
    manager = client._transport.app.state.backups
    manager.window.active = 1
    try:
        res = await client.post(URL + "/snapshots")
        assert res.status_code == 202, res.text
        for _ in range(100):
            if manager.window.closed:
                break
            await asyncio.sleep(0.02)
        assert manager.window.closed, manager.last
        assert (await client.post("/api/auth/login")).status_code == 503
        assert (await client.post(URL + "/snapshots")).status_code == 409
        assert (await client.post(URL + "/jobs/" + res.json()["id"] + "/cancel")).status_code == 200
        result = await wait(client, res)
        assert not result["maintenance"] and result["jobs"][0]["status"] == "cancelled"
    finally:
        manager.window.active = 0


async def test_schedule_and_retention(repo, authenticated_client):
    """每日单次执行，手动恢复点不受自动保留影响。"""
    zone = ZoneInfo("Asia/Shanghai")
    policy = BackupPolicy(enabled=True, daily=1, weekly=0, monthly=0, time="00:00")
    with repo.exclusive(initialize=True):
        repo.write("policy", policy.model_dump())
    now = utc_now().astimezone(zone)
    assert schedule(repo, now) <= now
    manager = authenticated_client._transport.app.state.backups
    await manager.start("create", "scheduler")
    await manager.worker
    assert manager.last.status == "succeeded", manager.last
    assert schedule(repo, now) > now
    item = repo.history()[0]
    old = item.model_copy(update={"created_at": now - timedelta(days=7), "id": "f" * 32})
    manual = old.model_copy(update={"automatic": False, "id": "e" * 32})
    assert expired([old, manual, item], policy, zone) == {old.id}
    assert not expired([old, item], policy.model_copy(update={"weekly": 2}), zone)


async def test_backup_permissions(client):
    """匿名无权读取仓库信息，路径不得逃逸。"""
    assert (await client.get(URL)).status_code == 401
    assert (await client.post(URL + "/snapshots")).status_code == 401
    await client.post("/api/auth/login", json={"username": "admin", "password": "Admin123456"})
    user = {
        "username": "backup_reader",
        "password": "BackupUser12345",
        "display_name": "普通用户",
        "role": "workspace_user",
        "status": "active",
    }
    assert (await client.post("/api/users", json=user)).is_success
    await client.post("/api/auth/logout")
    assert (await client.post("/api/auth/login", json={k: user[k] for k in ("username", "password")})).is_success
    assert (await client.get(URL)).status_code == 403
    assert (await client.post(URL + "/snapshots")).status_code == 403
    for action in ["/check", "/initialize", "/recovery-key/download", "/enable", "/restores",
                   "/snapshots/" + "f" * 32 + "/exports"]:
        assert (await client.post(URL + action, json={})).status_code == 403
    for path in ("assets/../secrets", "assets/a\\b", "/etc/passwd", "ai_secret.key"):
        with pytest.raises(BackupError):
            safe_name(path)


async def test_s3_legacy_read_only(repo, monkeypatch, tmp_path):
    """私有桶缺失时寻找历史本地文件和旧字体，不触发业务迁移。"""
    from app.core.exceptions import AppException
    from app.services.backups.objects import Source

    calls = []

    async def get(self, name, *, bucket_name=None, chunk_size=None):
        """仅模拟历史桶存量字体对象。"""
        calls.append(bucket_name)
        if bucket_name != "legacy":
            raise AppException(404, "OBJECT_NOT_FOUND", "missing")
        yield b"font"

    monkeypatch.setattr(Source, "iter_object_body", get)
    source = Source(get_settings().model_copy(update={"asset_storage_driver": "s3", "s3_public_bucket": "legacy"}))
    assert b"".join([b async for b in source.chunks("assets/1/file.png")]) == b"secret-asset" * 1000
    assert b"".join([b async for b in source.chunks("assets/1/file.woff2")]) == b"font"
    assert calls == [None, None, "legacy"]


async def test_config_guards(repo, authenticated_client, monkeypatch):
    """多进程和目录交叉时禁用，不能把密钥或路径通过请求修改。"""
    client = authenticated_client
    assert (await client.put(URL + "/policy", json={"backup_root": "/tmp"})).status_code == 422
    monkeypatch.setattr(get_settings(), "backend_multi_instance", True)
    assert not (await client.get(URL)).json()["available"]
    assert (await client.post(URL + "/snapshots")).status_code == 409
    monkeypatch.setattr(get_settings(), "backend_multi_instance", False)
    monkeypatch.setattr(get_settings(), "backup_root", str(get_settings().page_screenshot_local_root_path))
    assert not (await client.get(URL)).json()["available"]


async def test_invalid_ai_secret_blocks_publish(repo, authenticated_client, app_session):
    """原实例已错配业务密钥时不能生成标记为成功的恢复点。"""
    from app.models.ai_image_model import AiImageProviderConfig

    wrong = Fernet(Fernet.generate_key()).encrypt(b"fixture-only").decode()
    app_session.add(AiImageProviderConfig(name="独立凭证", provider_key="example", api_key_ciphertext=wrong))
    await app_session.commit()
    result = await wait(authenticated_client, await authenticated_client.post(URL + "/snapshots"))
    assert result["jobs"][0]["status"] == "failed"
    assert "AI 凭证解密失败" in result["jobs"][0]["message"]
    assert wrong not in str(result)
    assert not result["snapshots"] and not result["maintenance"]


@pytest.mark.parametrize("persistent", [False, True])
async def test_overview_snapshot_disappears(repo, authenticated_client, monkeypatch, persistent):
    """模拟列目录后清单消失，只有重新读取成功才能展示可用状态。"""
    original = Vault.history
    calls = 0

    def racing_history(vault):
        """首次读取模拟删除竞争，持续异常时验证重试上限。"""
        nonlocal calls
        calls += 1
        if persistent or calls == 1:
            raise FileNotFoundError("snapshot.meta")
        return original(vault)

    monkeypatch.setattr(Vault, "history", racing_history)
    result = (await authenticated_client.get(URL)).json()
    assert calls == 2
    assert result["state"] == ("storage_unavailable" if persistent else "ready")


async def test_exclusive_and_cleanup(repo, authenticated_client, monkeypatch):
    """并发写被拒绝，最后一个引用删除后回收共享文件。"""
    client = authenticated_client
    with repo.exclusive(initialize=True):
        assert (await client.put(URL + "/policy", json={})).status_code == 409
    result = await wait(client, await client.post(URL + "/snapshots"))
    sid = result["snapshots"][0]["id"]
    assert len(list(repo.objects.glob("*/*"))) == 1
    result = await wait(client, await client.delete(f"{URL}/snapshots/{sid}"))
    assert not result["snapshots"]
    from app.services.backups import collection

    blob = next(repo.objects.glob("*/*"))
    assert blob.name in repo.read("pending-gc")
    monkeypatch.setattr(collection, "utc_now", lambda: utc_now() + timedelta(days=2))
    await wait(client, await client.post(URL + "/snapshots?mode=lightweight"))
    assert not blob.exists() and not repo.read("pending-gc")


async def test_unreadable_snapshot_directory_stops_collection(repo, authenticated_client, monkeypatch):
    """目录读取失败或异常返回空清单时，不得删除已有恢复点依赖的文件。"""
    result = await wait(authenticated_client, await authenticated_client.post(URL + "/snapshots"))
    sid = result["snapshots"][0]["id"]
    blob = next(repo.objects.glob("*/*"))
    original = blob.read_bytes()
    listdir = os.listdir

    def unavailable(path):
        """模拟共享挂载临时失去目录读取权限。"""
        if path == repo.snapshots:
            raise PermissionError("不可读")
        return listdir(path)

    with repo.exclusive(), monkeypatch.context() as patch:
        patch.setattr(os, "listdir", unavailable)
        with pytest.raises(PermissionError):
            repo.collect(set())
        patch.setattr(os, "listdir", lambda path: [] if path == repo.snapshots else listdir(path))
        with pytest.raises(BackupError, match="停止清理"):
            repo.collect({sid})
    assert repo.summary(sid).count == 1
    assert blob.read_bytes() == original
    await wait(authenticated_client, await authenticated_client.post(URL + "/snapshots?mode=lightweight"))
    with repo.exclusive(), monkeypatch.context() as patch:
        patch.setattr(os, "listdir", lambda path: [n for n in listdir(path) if not n.startswith(sid)])
        with pytest.raises(BackupError, match="登记的恢复点缺失"):
            repo.collect(set())
    assert blob.read_bytes() == original
