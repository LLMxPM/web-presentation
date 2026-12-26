"""文件功能：无需启动应用即可生成恢复密钥、列举、预检和恢复加密备份。"""

import argparse
import os
import sys
from pathlib import Path

from app.db.backup import SnapshotError
from app.services.backups.crypto import BackupError, generate_key
from app.services.backups.engine import compatible, restore, validate
from app.services.backups.progress import Progress
from app.services.backups.vault import Vault


def main() -> int:
    """恢复只接受显式目标，不读取业务 DATABASE_URL 或 .env。"""
    parser = argparse.ArgumentParser(description="平台备份离线恢复工具")
    parser.add_argument("action", choices=("keygen", "list", "verify", "restore"))
    parser.add_argument("--root", type=Path, default=os.getenv("BACKUP_ROOT"))
    parser.add_argument("--key-file", type=Path, default=os.getenv("BACKUP_KEY_FILE"))
    parser.add_argument("--snapshot")
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--object-destination", type=Path, help="独立恢复专用的全新对象目录")
    args = parser.parse_args()
    if not args.key_file:
        parser.error("请指定 --key-file")
    if args.action == "keygen":
        generate_key(Path(args.key_file))
        print("已生成恢复密钥，请单独离线保存。")
        return 0
    if not args.root:
        parser.error("请指定 --root")
    vault = Vault(args.root, args.key_file)
    with vault.exclusive():
        if args.action == "list":
            for item in vault.history():
                print(item.model_dump_json())
            return 0
        if not args.snapshot:
            parser.error("请指定 --snapshot")
        item = vault.summary(args.snapshot)
        if item.mode == "lightweight":
            print("轻量回滚点仅含数据库和必要密钥，不含对象正文。请核对目标存储。")
        progress = Progress("verify", item.id, "offline")
        if args.action == "verify":
            validate(vault, item, progress)
            compatible(item)
            print(f"完整性及版本校验通过，恢复至少需 {item.logical_bytes + item.database_bytes} 字节本地空间。")
        else:
            if not args.destination:
                parser.error("请用 --destination 指定全新目录")
            restore(vault, item, args.destination, progress, os.getenv("WP_RESTORE_DATABASE_URL"),
                    object_target=args.object_destination, storage_source=os.getenv("WP_RESTORE_SETTINGS_DATABASE_URL"))
            print("已恢复至新目录。请核对当前对象存储连接后切换。" if item.mode == "lightweight"
                  else "已恢复至新目录。请使用本地存储驱动，在隔离环境核对密钥和服务配置后启动。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (BackupError, SnapshotError) as exc:
        sys.exit(str(exc))
    except Exception as exc:  # noqa: BLE001 - 离线命令只返回错误类型，禁止打印凭证和连接串
        sys.exit(f"操作失败（{type(exc).__name__}），请检查文件权限、空间、恢复目标和数据库连接。")
