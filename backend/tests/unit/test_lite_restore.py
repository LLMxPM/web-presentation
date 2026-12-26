"""文件功能：验证 Lite 试运行门禁、切换指针、意外重启、孤立暂存和恢复密钥归属。"""

import asyncio
import json

import pytest
from app.core.config import get_settings
from app.scripts import lite_supervisor
from app.services.backups import lite
from app.services.backups.restore import clean_abandoned
from app.services.backups.vault import backup_paths

pytestmark = pytest.mark.unit


def candidate(root, version):
    """模拟独立目录的最小文件集合，启动器不会读取当前业务卷。"""
    path = lite.directory(root, version)
    path.mkdir(parents=True)
    for name in ("web_presentation.db", "runtime_rsa_key.pem", "ai_secret.key"):
        (path / name).write_bytes(b"fixture")
    (path / "restore-settings.json").write_text(json.dumps({"runtime_rsa_key_id": "fixture"}))
    return path


async def test_trial_guard_and_backup_key(tmp_path, monkeypatch):
    """候选实例不可提前开始后台任务，切换后原仓库密钥仍在卷根。"""
    root = tmp_path / "volume"
    target = candidate(root, "a" * 32)
    from types import SimpleNamespace

    from app.services.backups.layout import bind_candidate

    monkeypatch.setenv("WP_LITE_VOLUME", str(root))
    bind_candidate(target, SimpleNamespace(mode="independent"), None)
    record = {"active": "", "pending": target.name}
    lite.publish(root, record)
    env = lite_supervisor.environment(root, target.name, True)
    assert env["DATABASE_URL"].endswith("/web_presentation.db") and env["AI_SECRET_ENCRYPTION_KEY"] == ""
    monkeypatch.setenv("WP_LITE_TRIAL", target.name)
    event = asyncio.Event()

    async def work():
        """只有通过门禁才能执行。"""
        event.set()

    task = lite.start_when_active(work(), name="restore-test")
    await asyncio.sleep(0.01)
    assert not event.is_set() and lite.trial_pending()
    lite_supervisor.finish(root, record, True)
    await asyncio.wait_for(task, timeout=2)
    assert event.is_set() and lite.outcome()["restore_result"] == "activated"
    backup = tmp_path / "repository"
    backup.mkdir()
    settings = get_settings().model_copy(
        update={
            "page_screenshot_local_root": str(target),
            "database_url": env["DATABASE_URL"],
            "backup_root": str(backup),
            "backup_key_file": "",
            "backend_multi_instance": False,
            "asset_storage_driver": "local",
        }
    )
    assert lite.supported(settings)
    assert backup_paths(settings) == (backup, root / "backup.key")


def test_interrupted_activation(tmp_path, monkeypatch):
    """模拟切换未提交即重启，始终恢复上个已提交版本。"""
    previous = candidate(tmp_path, "a" * 32)
    pending = candidate(tmp_path, "b" * 32)
    lite.publish(tmp_path, {"active": previous.name, "pending": pending.name})
    monkeypatch.setattr(lite_supervisor, "stopping", True)
    assert lite_supervisor.run(tmp_path, "unused") == 0
    state = lite.state(tmp_path)
    assert state["active"] == previous.name and state["result"] == "rolled_back"
    assert previous.exists() and pending.exists()
    (pending / "ai_secret.key").unlink()
    with pytest.raises(ValueError):
        lite_supervisor.environment(tmp_path, pending.name, True)


def test_abandoned_copy_cleanup(tmp_path, monkeypatch):
    """只清理带恢复会话标记的未提交副本，已有版本不参与回收。"""
    monkeypatch.setenv("WP_LITE_VOLUME", str(tmp_path))
    active, old, abandoned, other = [candidate(tmp_path, letter * 32) for letter in "abcd"]
    lite.publish(tmp_path, {"active": active.name, "previous": old.name})
    for path in (active, old, abandoned):
        work = tmp_path / ".wp-staging" / path.name
        work.mkdir(parents=True)
        (work / ".restore-session").touch()
    clean_abandoned(tmp_path)
    assert not abandoned.exists() and all(p.exists() for p in (active, old, other))


def test_split_and_light_versions(tmp_path, monkeypatch):
    """轻量回滚接续旧对象版本，断电回退不会选中待提交对象；离线时允许启动业务。"""
    from types import SimpleNamespace

    from app.services.backups.crypto import BackupError
    from app.services.backups.layout import bind_candidate

    root = tmp_path / "private"
    shared = tmp_path / "objects"
    monkeypatch.setenv("WP_LITE_VOLUME", str(root))
    monkeypatch.setenv("WP_LITE_OBJECT_BASE", str(shared))
    monkeypatch.setenv("OBJECT_STORAGE_LOCAL_ROOT", str(shared))
    old, new = [candidate(root, char * 32) for char in "ab"]
    objects = lite.directory(shared, old.name)
    objects.mkdir(parents=True)
    bind_candidate(old, SimpleNamespace(mode="independent"), objects, staged=objects.stat())
    env = lite_supervisor.environment(root, old.name, True)
    assert env["OBJECT_STORAGE_LOCAL_ROOT"] == str(objects)
    assert env["WP_OBJECT_MARKER"] == old.name
    monkeypatch.setenv("WP_LITE_OBJECT_VERSION", old.name)
    bind_candidate(new, SimpleNamespace(mode="lightweight"), None)
    shared.rename(tmp_path / "offline")
    with pytest.raises(BackupError):
        lite_supervisor.environment(root, old.name, True)
    trial = lite_supervisor.environment(root, new.name, True)
    assert trial["OBJECT_STORAGE_LOCAL_ROOT"] == str(objects)
    assert trial["WP_OBJECT_MARKER"] == old.name
    lite_supervisor.finish(root, {"active": old.name, "pending": new.name}, False)
    actual = lite_supervisor.environment(root, lite.state(root)["active"])
    assert old.name in actual["DATABASE_URL"] and actual["OBJECT_STORAGE_LOCAL_ROOT"] == str(objects)


def test_split_space_shortage(tmp_path, monkeypatch):
    """对象卷容量不足时拒绝预检，两个目标均未创建。"""
    from types import SimpleNamespace

    from app.services.backups import layout
    from app.services.backups.crypto import BackupError

    data, objects = tmp_path / "private" / "copy", tmp_path / "objects" / "copy"
    monkeypatch.setattr(layout.shutil, "disk_usage", lambda path: SimpleNamespace(
        free=16 if path == objects.parent else 1024))
    with pytest.raises(BackupError, match="对象卷空间不足"):
        layout.check_space(data, objects, SimpleNamespace(database_bytes=32, logical_bytes=128))
    assert not data.exists() and not objects.exists()


def test_split_orphan_cleanup(tmp_path, monkeypatch):
    """中断的候选仅在恢复正确挂载后回收，同名陌生目录保留。"""
    from types import SimpleNamespace

    from app.services.backups.layout import bind_candidate

    root, shared = tmp_path / "private", tmp_path / "shared"
    monkeypatch.setenv("WP_LITE_VOLUME", str(root))
    monkeypatch.setenv("WP_LITE_OBJECT_BASE", str(shared))
    lite.publish(root, {"active": ""})
    data = candidate(root, "f" * 32)
    objects = lite.directory(shared, data.name)
    objects.mkdir(parents=True)
    bind_candidate(data, SimpleNamespace(mode="independent"), objects, staged=objects.stat())
    work = root / ".wp-staging" / data.name
    work.mkdir(parents=True)
    (work / ".restore-session").touch()
    other = shared / "foreign"
    other.mkdir()
    with pytest.raises(lite.BackupError, match="发生变化"):
        bind_candidate(data, SimpleNamespace(mode="independent"), other, staged=objects.stat())
    assert not (other / ".wp-ready").exists()
    (objects / ".wp-ready").write_text("foreign")
    clean_abandoned(root)
    assert objects.exists() and data.exists() and work.exists()
    (objects / ".wp-ready").write_text(data.name)
    clean_abandoned(root)
    assert not objects.exists() and not data.exists() and not work.exists()


def test_lost_active_pointer(tmp_path):
    """有历史版本或副本时必须停机，不能静默启用旧根库。"""
    from app.services.backups.crypto import BackupError

    active = candidate(tmp_path, "a" * 32)
    (tmp_path / "web_presentation.db").write_bytes(b"old")
    with pytest.raises(BackupError, match="指针缺失"):
        lite.state(tmp_path)
    lite.publish(tmp_path, {"active": active.name})
    (tmp_path / ".wp-active.json").unlink()
    with pytest.raises(BackupError, match="指针缺失"):
        lite.state(tmp_path)
    assert json.loads((tmp_path / ".wp-active.copy.json").read_bytes())["active"] == active.name


@pytest.mark.parametrize("damage", ["missing", "modified", "manifest"])
def test_ready_marker_alone_is_insufficient(tmp_path, monkeypatch, damage):
    """对象卷仍带合法标记时，单个对象缺失或等长损坏同样阻止切换。"""
    import hashlib
    from types import SimpleNamespace

    from app.services.backups.crypto import BackupError
    from app.services.backups.layout import bind_candidate

    data, shared = tmp_path / "data", tmp_path / "objects"
    old, new = [candidate(data, char * 32) for char in "ab"]
    objects = lite.directory(shared, new.name)
    monkeypatch.setenv("WP_LITE_VOLUME", str(data))
    monkeypatch.setenv("OBJECT_STORAGE_LOCAL_ROOT", str(shared))
    monkeypatch.setenv("WP_LITE_OBJECT_BASE", str(shared))
    file = objects / "assets/file"
    file.parent.mkdir(parents=True)
    file.write_bytes(b"abc")
    entries = {"assets/file": [hashlib.sha256(b"abc").hexdigest(), 3]}
    bind_candidate(new, SimpleNamespace(mode="independent"), objects, entries, staged=objects.stat())
    lite_supervisor.environment(data, new.name, True)
    if damage == "missing":
        file.unlink()
    elif damage == "manifest":
        (new / ".wp-object-manifest.json").unlink()
    else:
        file.write_bytes(b"def")
    with pytest.raises((BackupError, OSError)):
        lite_supervisor.environment(data, new.name, True)
    lite_supervisor.finish(data, {"active": old.name, "pending": new.name}, False)
    assert lite.state(data)["active"] == old.name
    assert (objects / ".wp-ready").is_file()


async def test_rebind_drain_and_cancel(monkeypatch):
    """在途写入退场前不能切换，等待被取消后仍可正常接收写入。"""
    from app.services.backups import window

    gate = window.WriteWindow()
    gate.active = 1
    monkeypatch.setattr(window, "busy", lambda _: False)
    entered = asyncio.Event()

    async def switch():
        """模拟取得切换窗口。"""
        async with gate.drain("unused"):
            entered.set()

    task = asyncio.create_task(switch())
    await asyncio.sleep(0)
    assert not entered.is_set() and gate.closed
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not gate.closed
    gate.active = 0
    await switch()
    assert entered.is_set() and not gate.closed


async def test_probe_never_deletes_unowned_object():
    """写入失败不执行删除；读取失败仅删除本次创建的特定版本。"""
    from unittest.mock import AsyncMock, MagicMock

    from app.services.backups.probe import ProbeStorage

    probe = ProbeStorage(get_settings())
    client = AsyncMock()
    probe._s3_client = MagicMock()
    probe._s3_client.return_value.__aenter__.return_value = client
    client.put_object.side_effect = OSError("拒绝写入")
    with pytest.raises(OSError):
        await probe.remote(b"probe")
    client.delete_object.assert_not_awaited()
    client.put_object.side_effect = None
    client.put_object.return_value = {"VersionId": "new"}
    client.get_object.side_effect = OSError("拒绝读取")
    with pytest.raises(OSError):
        await probe.remote(b"probe")
    request = client.put_object.await_args.kwargs
    assert request["IfNoneMatch"] == "*"
    client.delete_object.assert_awaited_once_with(Bucket=request["Bucket"], Key=request["Key"], VersionId="new")


def test_activation_commit_sync_error_keeps_candidate(tmp_path, monkeypatch):
    """模拟主指针已替换、目录同步失败，拒绝重开旧库写窗口或删除已交接副本。"""
    from types import SimpleNamespace

    from app.services.backups import crypto, window
    from app.services.backups.restore import RestorePlan
    from app.services.backups.sessions import RestoreSessions

    root = tmp_path / "data"
    root.mkdir()
    monkeypatch.setenv("WP_LITE_VOLUME", str(root))
    monkeypatch.setattr(lite, "supported", lambda *a, **kw: True)
    monkeypatch.setattr(window, "busy", lambda _: False)
    lite.publish(root, {"active": ""})
    target = candidate(root, "a" * 32)
    gate = window.WriteWindow()
    session = RestoreSessions(SimpleNamespace(window=gate))
    session.status = SimpleNamespace(id=target.name, snapshot=SimpleNamespace(mode="independent"))
    session.progress = SimpleNamespace(begin=lambda _: None, check=lambda: None)
    session.plan = RestorePlan(get_settings(), SimpleNamespace(snapshot_id=None), target.name)
    session.plan.created = True

    def fail(_):
        """模拟目录同步时设备返回 I/O 错误。"""
        raise OSError("EIO")

    monkeypatch.setattr(crypto, "sync_dir", fail)
    with pytest.raises(OSError, match="EIO"):
        session.activate()
    assert gate.closed and gate.switching
    session.plan.discard()
    assert lite.state(root)["pending"] == target.name and target.is_dir()
