"""文件功能：验证独立加密包、管理员权限、导入边界、恢复确认和副本清理。"""

import asyncio
import base64
import hashlib
import io
import sqlite3
import zipfile
from contextlib import closing
from datetime import timedelta

import pytest
from app.core.config import get_settings
from app.core.time_utils import utc_now
from app.services.backups.archive import unpack_archive
from app.services.backups.crypto import BackupError
from app.services.backups.progress import Progress
from cryptography.fernet import Fernet

from tests.api.test_admin_backups import URL, wait
from tests.api.test_admin_backups import (
    repo as repo,  # noqa: PLC0414 - 在本模块注册同名 pytest 夹具
)

pytestmark = pytest.mark.api
ORIGIN = {"origin": "http://nas.test"}
ROOT = URL + "/restores"


async def settled(client, path, expected):
    """轮询到目标阶段，失败时显示完整的脱敏进度。"""
    for _ in range(300):
        status = (await client.get(path)).json()
        if status["state"] == expected:
            return status
        assert status["state"] in {"checking", "restoring"}, status
        await asyncio.sleep(0.03)
    raise AssertionError("恢复超时")


async def package(client):
    """后一个恢复点复用首个对象，下载不可遗漏共享密文。"""
    await wait(client, await client.post(URL + "/snapshots"))
    sid = (await wait(client, await client.post(URL + "/snapshots")))["snapshots"][0]["id"]
    view = await wait(client, await client.post(f"{URL}/snapshots/{sid}/exports"))
    job = view["jobs"][0]
    assert job["status"] == "succeeded" and job["download_until"]
    path = f"{URL}/exports/{job['id']}/download"
    data = await client.get(path)
    assert data.headers["cache-control"] == "no-store" and len(data.content) == job["archive_bytes"]
    part = await client.get(path, headers={"Range": "bytes=12-23"})
    assert part.status_code == 206 and part.content == data.content[12:24]
    with zipfile.ZipFile(io.BytesIO(data.content)) as archive:
        assert len(archive.namelist()) == 5
        assert set(archive.namelist()) >= {
            "identity",
            *(f"snapshots/{sid}.{ext}" for ext in ("db", "index", "meta")),
        }
    return path, sid, data.content


async def upload(client, data):
    """分片重试可幂等，错位或错误摘要拒绝。"""
    response = await client.post(ROOT, json={"size": len(data)})
    assert response.status_code == 201, response.text
    path = ROOT + "/" + response.json()["id"]
    part = path + "/parts/0"
    assert (await client.put(path + "/parts/1", content=data)).status_code == 409
    assert (await client.put(part, content=data, headers={"x-part-sha256": "0" * 64})).status_code == 409
    for _ in range(2):
        result = await client.put(part, content=data, headers={"x-part-sha256": hashlib.sha256(data).hexdigest()})
        assert result.json()["received"] == len(data)
    assert (await client.put(part, content=b"X" + data[1:])).status_code == 409
    return path


async def test_portable_restore(repo, authenticated_client, monkeypatch):
    """删除源点、移走整个仓库后仍可恢复。执行绑定预检且不会覆盖当前数据。"""
    client = authenticated_client
    settings = get_settings()
    monkeypatch.setattr(settings, "cors_origins", list(ORIGIN.values()))
    download, sid, data = await package(client)
    key = base64.urlsafe_b64encode(repo.key)
    assert key not in data and b"secret-asset" not in data
    await wait(client, await client.delete(f"{URL}/snapshots/{sid}"))
    assert (await client.get(download)).status_code == 410
    repo.root.rename(repo.root.with_name("offline"))
    path = await upload(client, data)
    assert (await client.post(path + "/preflight", json={"key": key.decode()})).status_code == 202
    checked = await settled(client, path, "checked")
    assert checked["snapshot"]["id"] == sid and key.decode() not in str(checked)
    auth = {"confirmation": checked["confirmation"], "password": "Admin123456"}
    for extra, code in [({"password": "wrong"}, 403), ({"confirmation": "stale"}, 409), ({"use_historical": True}, 409), ({}, 202)]:
        result = await client.post(path + "/execute", headers=ORIGIN, json={**auth, **extra})
        assert result.status_code == code, result.text
    status = await settled(client, path, "ready")
    assert not status["can_activate"]
    assert (await client.post(path + "/activate", headers=ORIGIN, json=auth)).status_code == 409
    root = settings.page_screenshot_local_root_path
    target = root / ".wp-versions" / status["id"]
    assert (target / "assets/1/file.png").read_bytes() == (root / "assets/1/file.png").read_bytes()
    with closing(sqlite3.connect(target / "web_presentation.db")) as db:
        assert db.execute("SELECT count(*) FROM user_sessions").fetchone() == (0,)
    assert (await client.post(path + "/cancel")).status_code == 202
    assert not target.exists() and (await client.get("/api/auth/me")).is_success


async def test_wrong_key_and_session(repo, authenticated_client):
    """错误密钥、旧登录会话、已取消的任务均不可继续使用。"""
    client = authenticated_client
    download, sid, data = await package(client)
    path = await upload(client, data)
    await client.post(path + "/preflight", json={"key": Fernet.generate_key().decode()})
    await settled(client, path, "failed")
    assert repo.summary(sid).id == sid
    view = await client.post(ROOT, json={"snapshot_id": sid})
    path = ROOT + "/" + view.json()["id"]
    await client.post(path + "/preflight", json={})
    await settled(client, path, "checked")
    assert (await client.post(path + "/cancel")).status_code == 202
    assert (await client.post(path + "/preflight", json={})).status_code == 409
    await client.post("/api/auth/logout")
    assert (await client.get(download)).status_code == 401
    await client.post("/api/auth/login", json={"username": "admin", "password": "Admin123456"})
    for url in (download, path):
        assert (await client.get(url)).status_code == 410


async def test_restore_expiry_and_conflicts(repo, authenticated_client, monkeypatch):
    """过期不允许重放，预检后删除恢复点不得继续执行。"""
    client = authenticated_client
    monkeypatch.setattr(get_settings(), "cors_origins", list(ORIGIN.values()))
    download, sid, _ = await package(client)
    manager = client._transport.app.state.backups
    key = download.split("/")[-2]
    path, _, _ = manager.exports.paths[key]
    manager.exports.paths[key] = (path, utc_now() - timedelta(seconds=1), sid)
    assert (await client.get(download)).status_code == 410
    manager.exports.clean()
    assert not path.exists()
    response = await client.post(ROOT, json={"size": 10})
    url = ROOT + "/" + response.json()["id"]
    assert (await client.post(ROOT, json={"size": 10})).status_code == 409
    manager.restores.status.expires_at = utc_now() - timedelta(seconds=1)
    assert (await client.get(url)).status_code == 410
    view = await client.post(ROOT, json={"snapshot_id": sid})
    url = ROOT + "/" + view.json()["id"]
    assert (await client.get(URL)).json()["restore_session_id"] == view.json()["id"]
    await client.post(url + "/preflight", json={})
    checked = await settled(client, url, "checked")
    await wait(client, await client.delete(f"{URL}/snapshots/{sid}"))
    bad = await client.post(url + "/execute", headers=ORIGIN, json={"password": "private-value"})
    assert bad.status_code == 422 and "private-value" not in bad.text
    auth = {"confirmation": checked["confirmation"], "password": "Admin123456"}
    assert (await client.post(url + "/execute", headers=ORIGIN, json=auth)).status_code == 202
    await settled(client, url, "failed")


@pytest.mark.parametrize("entry", ["../other", "/identity", "backup.key", "objects/aa/" + "b" * 64, "jobs"])
def test_invalid_archive(tmp_path, entry):
    """未列入白名单的条目绝不写入暂存目录。"""
    path = tmp_path / "test.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("identity", b"test")
        archive.writestr(entry, b"bad")
    with pytest.raises(BackupError):
        unpack_archive(path, tmp_path / "dest", Progress("verify", "test", "fixture"))
    assert not list((tmp_path / "dest").iterdir())
