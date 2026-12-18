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
    record = {"active": "", "pending": target.name}
    lite.publish(root, record)
    env = lite_supervisor.environment(root, target.name, True)
    assert env["DATABASE_URL"].endswith("/web_presentation.db") and env["AI_SECRET_ENCRYPTION_KEY"] == ""
    monkeypatch.setenv("WP_LITE_VOLUME", str(root))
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
