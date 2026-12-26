"""文件功能：监督 Lite 服务组停启，试运行新副本，按就绪结果原子启用或回退。"""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from app.services.backups.crypto import BackupError
from app.services.backups.layout import bind_environment
from app.services.backups.lite import directory, publish, state

ROOT = Path("/app/backend/data")
DB = "web_presentation.db"
DEFAULT_DB = f"sqlite+aiosqlite:///{ROOT}/{DB}"
PROBES = ("8000/readyz", "7373/__runtime_readyz", "7400/readyz", "80/healthz")
stopping = False


def stop(*_):
    """收到外部停机信号时不得继续切换。"""
    global stopping
    stopping = True


def environment(root: Path, version: str, trial=False):
    """每次从容器原始环境组装子进程，避免继承旧进程生成的 AI 密钥。"""
    env = os.environ.copy()
    env["WP_LITE_VOLUME"] = str(root)
    env.pop("WP_LITE_TRIAL", None)
    settings = {}
    if not version and (root / ".wp-ever-active").exists():
        db = root / DB
        if db.is_symlink() or not db.is_file() or not db.stat().st_size:
            raise BackupError("卷根数据库缺失，禁止初始化空库。")
    if version:
        data = directory(root, version)
        for name in (DB, "runtime_rsa_key.pem", "ai_secret.key", "restore-settings.json"):
            path = data / name
            if not path.is_file() or path.is_symlink() or not path.stat().st_size:
                raise ValueError("恢复副本不完整。")
        settings = json.loads((data / "restore-settings.json").read_bytes())
        env.update(
            DATABASE_URL=f"sqlite+aiosqlite:///{data}/{DB}",
            PAGE_SCREENSHOT_LOCAL_ROOT=str(data),
            RUNTIME_RSA_KEY_ID=settings["runtime_rsa_key_id"],
            AI_SECRET_ENCRYPTION_KEY="",
            RUNTIME_RSA_PRIVATE_KEY="",
            RUNTIME_RSA_PRIVATE_KEY_FILE="",
        )
        if trial:
            env["WP_LITE_TRIAL"] = version
            env["PLATFORM_LITE_RUN_MIGRATIONS"] = "false"
    bind_environment(env, root, version, settings, trial)
    return env


def ready():
    """逐项探测同容器服务，不走外部 HTTP 代理。"""
    opener = build_opener(ProxyHandler({}))
    try:
        for target in PROBES:
            with opener.open("http://127.0.0.1:" + target, timeout=2) as response:
                if response.status != 200:
                    return False
        return True
    except OSError:
        return False


def terminate(child):
    """等服务组关闭 SQLite 文件句柄后才启动下一组。"""
    if child.poll() is None:
        child.terminate()
    child.wait()


def finish(root, record, success):
    """整个切换只有一个持久化提交点，断电后未提交的候选一律回退。"""
    old, new = record["active"], record["pending"]
    publish(
        root,
        {
            "active": new if success else old,
            "previous": old if success else record.get("previous", ""),
            "id": new,
            "result": "activated" if success else "rolled_back",
        },
    )


def run(root: Path, script: str):
    """仅在排空信号出现时重启，普通服务退出沿用容器重启策略。"""
    initial = state(root)
    if initial.get("pending"):
        finish(root, initial, False)
    child = None
    try:
        while not stopping:
            if child is None:
                child = subprocess.Popen(["sh", script, "serve"], env=environment(root, state(root)["active"]))
            if child.poll() is not None:
                return child.returncode
            record = state(root)
            if not record.get("pending"):
                time.sleep(1)
                continue
            terminate(child)
            child = None
            success = False
            try:
                env = environment(root, record["pending"], True)
                child = subprocess.Popen(["sh", script, "serve"], env=env)
                deadline = time.monotonic() + 120
                while not stopping and child.poll() is None and time.monotonic() < deadline:
                    if ready() and child.poll() is None and not stopping:
                        success = True
                        break
                    time.sleep(1)
            except (BackupError, OSError, ValueError, KeyError, TypeError):
                print("Lite 候选启动失败，正在回退。", flush=True)
            if not success and child:
                terminate(child)
                child = None
            finish(root, record, success)
            print("Lite 已启用恢复副本。" if success else "Lite 已回退到切换前数据。", flush=True)
    finally:
        if child:
            terminate(child)
    return 0


def main():
    """自定义数据库或存储布局继续原启动路径，不自动接管非标准部署。"""
    script = sys.argv[1]
    standard = (
        os.getenv("DATABASE_URL", DEFAULT_DB) == DEFAULT_DB
        and os.getenv("PAGE_SCREENSHOT_LOCAL_ROOT", "data") in ("data", str(ROOT))
        and os.getenv("REDIS_URL", "memory://lite").startswith("memory://")
        and not os.getenv("RUNTIME_RSA_PRIVATE_KEY")
        and not os.getenv("RUNTIME_RSA_PRIVATE_KEY_FILE")
        and not os.getenv("AI_SECRET_ENCRYPTION_KEY")
    )
    if not standard:
        if state(ROOT)["active"]:
            raise SystemExit("已有活动恢复版本，请检查 Lite 数据目录、凭证与运行配置。")
        os.environ.pop("WP_LITE_VOLUME", None)
        os.environ.pop("WP_LITE_TRIAL", None)
        os.execvp("sh", ["sh", script, "serve"])
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    return run(ROOT, script)


if __name__ == "__main__":
    sys.exit(main())
