"""文件功能：提供 Alembic 迁移运行环境，统一接入应用配置与模型元数据。"""

# Ruff 视这些模型导入为未使用，但它们负责注册 Alembic 元数据。
# ruff: noqa: F401

from logging.config import fileConfig

from alembic import context
from app.core.config import get_settings
from app.db.base import Base
from app.db.migrations import configure_migration_transactions
from app.models import (
    AiChatModelConfig,
    AiChatProviderConfig,
    AiChatSlotBinding,
    Page,
    Project,
    User,
    UserSession,
    Workspace,
    WorkspaceFontConfig,
    WorkspaceMember,
)
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.database_url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """离线模式只依赖数据库 URL 执行迁移脚本生成。"""

    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    """在线模式下使用真实连接执行业务迁移。"""

    context.configure(connection=connection, target_metadata=target_metadata, transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """在线模式通过异步引擎连接数据库并执行迁移。"""

    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    configure_migration_transactions(connectable)

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    import asyncio

    asyncio.run(run_migrations_online())
