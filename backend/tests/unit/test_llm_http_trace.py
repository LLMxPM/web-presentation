"""文件功能：验证开发环境 LLM HTTP trace 的记录、脱敏和 resolver 注入行为。"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import httpx2
import pytest
from app.ai.chat_model_types import ResolvedChatModel
from app.ai.llm_http_trace import (
    build_llm_http_trace_client,
    build_llm_http_trace_hooks,
    clear_llm_http_trace_client_cache,
)
from app.ai.model_budget import derive_model_run_budget
from app.ai.pydantic_model_resolver import PydanticLlmModelResolver
from app.core.config import AppSettings, get_settings
from app.models.enums import RecordStatus


async def test_llm_http_trace_hooks_should_write_redacted_jsonl(tmp_path: Path) -> None:
    """trace hook 应记录请求与响应摘要，并脱敏 headers、token 字段和 URL 密钥参数。"""

    async def handler(request: httpx2.Request) -> httpx2.Response:
        """模拟供应商响应，并确认 request hook 读取请求体后不影响后续发送。"""

        assert b"hello" in request.content
        return httpx2.Response(
            200,
            headers={"set-cookie": "session=secret", "x-request-id": "req-test"},
            json={"ok": True},
        )

    hooks = build_llm_http_trace_hooks(
        trace_dir=tmp_path,
        body_max_bytes=20_000,
        metadata={"llm_config_id": 7, "provider_key": "openai", "model_id": "gpt-test"},
    )
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler), event_hooks=hooks) as client:
        response = await client.post(
            "https://api.example.com/v1/chat/completions?api_key=url-secret&key=goog-secret&x=1",
            headers={
                "Authorization": "Bearer sk-test-token-value",
                "X-Api-Key": "sk-header",
                "x-goog-api-key": "goog-header-secret",
            },
            json={
                "model": "gpt-test",
                "max_tokens": 123,
                "api_key": "sk-body",
                "messages": [{"role": "user", "content": "hello"}],
                "metadata": {"token": "secret-token"},
            },
        )

    assert response.status_code == 200
    records = _read_trace_records(tmp_path)
    assert [item["event"] for item in records] == ["llm.http.request", "llm.http.response"]

    request_record = records[0]
    assert request_record["provider_key"] == "openai"
    assert request_record["url"] == "https://api.example.com/v1/chat/completions?api_key=[redacted]&key=[redacted]&x=1"
    assert request_record["headers"]["authorization"] == "[redacted]"
    assert request_record["headers"]["x-api-key"] == "[redacted]"
    assert request_record["headers"]["x-goog-api-key"] == "[redacted]"
    assert "goog-header-secret" not in json.dumps(request_record)
    assert "goog-secret" not in json.dumps(request_record)
    assert "\"content\":\"hello\"" in request_record["body"]["content"]
    assert "\"max_tokens\":123" in request_record["body"]["content"]
    assert "sk-body" not in request_record["body"]["content"]
    assert "secret-token" not in request_record["body"]["content"]

    response_record = records[1]
    assert response_record["status_code"] == 200
    assert response_record["headers"]["set-cookie"] == "[redacted]"
    assert response_record["headers"]["x-request-id"] == "req-test"
    assert response_record["duration_ms"] is not None


async def test_llm_http_trace_hooks_should_capture_redacted_error_response_body(tmp_path: Path) -> None:
    """非 2xx 响应应记录脱敏 body，且读取 trace 后调用方仍能读取响应内容。"""

    async def handler(request: httpx2.Request) -> httpx2.Response:
        """返回一个包含供应商错误详情和敏感字段的模拟响应。"""

        _ = request
        return httpx2.Response(
            400,
            json={
                "error": {
                    "code": 400,
                    "message": "invalid_request",
                    "api_key": "sk-response-secret",
                    "metadata": {"token": "response-token"},
                }
            },
        )

    hooks = build_llm_http_trace_hooks(
        trace_dir=tmp_path,
        body_max_bytes=20_000,
        metadata={"llm_config_id": 7, "provider_key": "openrouter", "model_id": "gpt-test"},
    )
    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler), event_hooks=hooks) as client:
        response = await client.post("https://api.example.com/v1/chat/completions", json={"model": "gpt-test"})

    assert response.status_code == 400
    assert response.json()["error"]["message"] == "invalid_request"
    response_record = _read_trace_records(tmp_path)[1]
    assert response_record["status_code"] == 400
    assert response_record["body"]["format"] == "json"
    assert "invalid_request" in response_record["body"]["content"]
    assert "sk-response-secret" not in response_record["body"]["content"]
    assert "response-token" not in response_record["body"]["content"]


def test_llm_http_trace_settings_should_validate_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """配置应保留稳定默认值，并拒绝无效的请求体大小上限。"""

    monkeypatch.delenv("AI_LLM_HTTP_TRACE_BODY_MAX_BYTES", raising=False)
    monkeypatch.delenv("AI_LLM_HTTP_TRACE_DIR", raising=False)
    settings = AppSettings(_env_file=None)

    assert settings.ai_llm_http_trace_body_max_bytes == 200_000
    assert settings.ai_llm_http_trace_dir_path.name == "llm-http-trace"
    with pytest.raises(ValueError, match="AI_LLM_HTTP_TRACE_BODY_MAX_BYTES"):
        AppSettings(_env_file=None, ai_llm_http_trace_body_max_bytes=0)


async def test_model_resolver_should_inject_trace_client_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """开启 trace 后，模型 resolver 应把 trace client 注入 Pydantic AI provider。"""

    monkeypatch.setenv("AI_LLM_HTTP_TRACE_ENABLED", "true")
    monkeypatch.setenv("AI_LLM_HTTP_TRACE_DIR", str(tmp_path))
    get_settings.cache_clear()
    clear_llm_http_trace_client_cache()

    config = ResolvedChatModel(
        id=99,
        scope="personal",
        name="trace-openai",
        status=RecordStatus.ACTIVE.value,
        provider_config_id=199,
        provider_config_name="trace-openai-provider",
        provider_key="openai",
        provider_name="OpenAI",
        provider_status=RecordStatus.ACTIVE.value,
        base_url="https://api.example.com/v1",
        api_key_ciphertext=None,
        model_id="gpt-test",
        protocol_key="openai_chat",
        catalog_version="v1",
        capability={"supports_tool_call": True},
        advanced_config={},
        budget=derive_model_run_budget(128_000),
    )

    expected_client: httpx2.AsyncClient | None = None
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", DeprecationWarning)
            model = PydanticLlmModelResolver().resolve_model(config)
        expected_client = build_llm_http_trace_client(config)
        assert not [item for item in caught if issubclass(item.category, DeprecationWarning)]
        assert isinstance(expected_client, httpx2.AsyncClient)
        assert model.client._client is expected_client
        assert expected_client is not None
        assert len(expected_client.event_hooks["request"]) == 1
        assert len(expected_client.event_hooks["response"]) == 1
    finally:
        if expected_client is not None:
            await expected_client.aclose()
        clear_llm_http_trace_client_cache()
        get_settings.cache_clear()


def _read_trace_records(trace_dir: Path) -> list[dict]:
    """读取 trace 目录中的 JSONL 记录，测试只生成一个文件。"""

    trace_files = list(trace_dir.glob("llm-http-*.jsonl"))
    assert len(trace_files) == 1
    return [json.loads(line) for line in trace_files[0].read_text(encoding="utf-8").splitlines()]
