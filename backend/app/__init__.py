"""文件功能：按需导出后台入口，确保离线恢复不初始化业务应用或生成业务密钥。"""

from importlib import import_module

__all__ = ["create_app", "main"]


def __getattr__(name: str):
    """仅在显式导入入口函数时加载 FastAPI，脚本可在原服务配置失效时运行。"""
    if name not in __all__:
        raise AttributeError(name)
    module = import_module("app.main")
    globals().update(create_app=module.create_app, main=module.main)
    return globals()[name]
