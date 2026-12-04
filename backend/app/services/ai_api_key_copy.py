"""文件功能：提供同范围、带权限校验的聊天/生图供应商 API Key 服务端复用能力。"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.secret_cipher import LlmSecretCipher
from app.core.exceptions import AppException
from app.models.ai_chat_model import AiChatProviderConfig
from app.models.ai_image_model import AiImageProviderConfig
from app.models.enums import AiLlmConfigScope, UserRole
from app.schemas.model_config import ApiKeyCopySource


async def resolve_copied_api_key_ciphertext(
    session: AsyncSession,
    *,
    source: ApiKeyCopySource,
    target_scope: str,
    user_id: int,
    user_role: str,
    cipher: LlmSecretCipher | None = None,
) -> str:
    """校验源连接可见性与同范围权限后，解密并重新加密返回独立密文副本。"""

    row = (
        await session.get(AiChatProviderConfig, source.provider_config_id)
        if source.domain == "chat"
        else await session.get(AiImageProviderConfig, source.provider_config_id)
    )
    if row is None:
        raise AppException(status_code=404, code="AI_API_KEY_SOURCE_NOT_FOUND", detail="要复用密钥的源供应商连接不存在。")

    is_admin = user_role == UserRole.PLATFORM_ADMIN.value
    readable = row.scope == AiLlmConfigScope.GLOBAL.value or row.user_id == user_id
    if not readable:
        raise AppException(status_code=404, code="AI_API_KEY_SOURCE_NOT_FOUND", detail="要复用密钥的源供应商连接不存在。")

    if row.scope != target_scope:
        raise AppException(
            status_code=403,
            code="AI_API_KEY_COPY_SCOPE_FORBIDDEN",
            detail="禁止跨作用域复用供应商密钥。",
        )

    editable = (row.scope == AiLlmConfigScope.GLOBAL.value and is_admin) or (
        row.scope == AiLlmConfigScope.PERSONAL.value and row.user_id == user_id
    )
    if not editable:
        raise AppException(
            status_code=403,
            code="AI_API_KEY_COPY_FORBIDDEN",
            detail="没有权限复用该供应商连接的密钥。",
        )

    secret_cipher = cipher or LlmSecretCipher()
    plain_secret = secret_cipher.decrypt(row.api_key_ciphertext)
    if not plain_secret:
        raise AppException(status_code=400, code="AI_API_KEY_SOURCE_EMPTY", detail="源供应商连接尚未配置 API Key。")

    encrypted = secret_cipher.encrypt(plain_secret)
    assert encrypted is not None
    return encrypted
