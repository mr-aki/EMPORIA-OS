import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from emporia_api.cors import install_cors_middleware, parse_cors_origins


def test_parse_cors_origins_deduplicates_and_ignores_empty_entries():
    assert parse_cors_origins(
        " https://app.example.com, ,https://admin.example.com,https://app.example.com "
    ) == ["https://app.example.com", "https://admin.example.com"]


def test_parse_cors_origins_rejects_unsafe_or_malformed_values():
    invalid_origins = (
        "*",
        "https://*.example.com",
        "https://app.example.com/path",
        "https://app.example.com?debug=true",
        "https://app.example.com#fragment",
        "https://user:password@app.example.com",
        "javascript://app.example.com",
        "https://app.example.com:99999",
        "https://app.example.com:",
        "https://app example.com",
        r"https://app.example.com\@evil.example",
    )

    for value in invalid_origins:
        with pytest.raises(ValueError, match="Invalid CORS origin"):
            parse_cors_origins(value)


def test_configured_origin_can_preflight_authenticated_idempotent_requests():
    application = FastAPI()
    install_cors_middleware(application, "https://app.example.com")

    @application.post("/resource")
    def create_resource():
        return {"created": True}

    response = TestClient(application).options(
        "/resource",
        headers={
            "Origin": "https://app.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,idempotency-key",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://app.example.com"
    assert "authorization" in response.headers["access-control-allow-headers"].lower()
    assert "idempotency-key" in response.headers["access-control-allow-headers"].lower()
    assert "access-control-allow-credentials" not in response.headers


def test_unconfigured_origins_do_not_install_cors_middleware():
    application = FastAPI()
    install_cors_middleware(application, " , ")

    @application.get("/resource")
    def read_resource():
        return {"ok": True}

    response = TestClient(application).get(
        "/resource",
        headers={"Origin": "https://app.example.com"},
    )
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers

def test_unlisted_origin_is_denied_cors_preflight():
    application = FastAPI()
    install_cors_middleware(application, "https://app.example.com")

    @application.post("/resource")
    def create_resource():
        return {"created": True}

    response = TestClient(application).options(
        "/resource",
        headers={
            "Origin": "https://attacker.example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,idempotency-key",
        },
    )

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
