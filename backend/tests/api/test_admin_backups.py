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
        assert result["available"], result
        if result["jobs"] and result["jobs"][0]["status"] != "running":
            assert result["jobs"][0]["id"] == response.json()["id"]
            return result
        await asyncio.sleep(0.04)
    raise AssertionError("任务超时")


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


async def test_exclusive_and_cleanup(repo, authenticated_client):
    """并发写被拒绝，最后一个引用删除后回收共享文件。"""
    client = authenticated_client
    with repo.exclusive(initialize=True):
        assert (await client.put(URL + "/policy", json={})).status_code == 409
    result = await wait(client, await client.post(URL + "/snapshots"))
    sid = result["snapshots"][0]["id"]
    assert len(list(repo.objects.glob("*/*"))) == 1
    result = await wait(client, await client.delete(f"{URL}/snapshots/{sid}"))
    assert not result["snapshots"]
    assert not list(repo.objects.glob("*/*"))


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
