from emporia_api.providers import ProviderReply


def _chat_body(max_tokens: int = 64) -> dict:
    return {
        "provider": "openai",
        "model": "gpt-5",
        "messages": [{"role": "user", "content": "Summarize current product demand."}],
        "max_tokens": max_tokens,
    }


class FakeGateway:
    def __init__(self):
        self.calls = []

    async def complete(self, request):
        self.calls.append(request)
        return ProviderReply(
            provider="openai",
            model="gpt-5",
            content="Validate demand with recent marketplace evidence.",
            prompt_tokens=24,
            completion_tokens=12,
            total_tokens=36,
            request_id="chat-rate-limit-test",
        )


def _register_second_workspace(client) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "second-workspace@example.com",
            "password": "AnotherStrongPassword!2026",
            "display_name": "Second Owner",
            "workspace_name": "Second Workspace",
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_ai_chat_rate_limit_is_workspace_scoped_and_returns_retry_after(
    client, auth_headers, monkeypatch
):
    monkeypatch.setattr("emporia_api.main.settings.chat_requests_per_minute", 1)
    gateway = FakeGateway()
    monkeypatch.setattr("emporia_api.main.provider_gateway", gateway)

    first = client.post("/api/v1/ai/chat", headers=auth_headers, json=_chat_body())
    throttled = client.post("/api/v1/ai/chat", headers=auth_headers, json=_chat_body())
    second_workspace = _register_second_workspace(client)
    independent = client.post(
        "/api/v1/ai/chat", headers=second_workspace, json=_chat_body()
    )

    assert first.status_code == 200, first.text
    assert throttled.status_code == 429
    assert throttled.json()["detail"] == "Workspace AI chat request rate limit reached"
    assert 1 <= int(throttled.headers["retry-after"]) <= 60
    assert independent.status_code == 200, independent.text
    assert len(gateway.calls) == 2


def test_ai_chat_output_limit_is_checked_before_consuming_rate_slot(
    client, auth_headers, monkeypatch
):
    monkeypatch.setattr("emporia_api.main.settings.chat_max_output_tokens", 32)
    monkeypatch.setattr("emporia_api.main.settings.chat_requests_per_minute", 1)
    gateway = FakeGateway()
    monkeypatch.setattr("emporia_api.main.provider_gateway", gateway)

    oversized = client.post(
        "/api/v1/ai/chat", headers=auth_headers, json=_chat_body(max_tokens=33)
    )
    allowed = client.post(
        "/api/v1/ai/chat", headers=auth_headers, json=_chat_body(max_tokens=32)
    )

    assert oversized.status_code == 422
    assert oversized.json()["detail"] == (
        "Requested max_tokens exceeds the server AI chat output limit of 32"
    )
    assert allowed.status_code == 200, allowed.text
    assert len(gateway.calls) == 1
