"""Explicit-origin CORS configuration for browser-based EMPORIA clients."""

from urllib.parse import urlsplit

from fastapi import FastAPI
from starlette.middleware.cors import CORSMiddleware


def parse_cors_origins(value: str) -> list[str]:
    """Parse and validate a comma-separated list of HTTP(S) origins."""
    origins: list[str] = []
    for raw_origin in value.split(","):
        origin = raw_origin.strip()
        if not origin:
            continue
        try:
            parsed = urlsplit(origin)
            hostname = parsed.hostname
            # Accessing .port validates malformed and out-of-range ports.
            parsed.port
        except ValueError as exc:
            raise ValueError(f"Invalid CORS origin: {origin!r}") from exc
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
            or origin == "*"
        ):
            raise ValueError(f"Invalid CORS origin: {origin!r}")
        if origin not in origins:
            origins.append(origin)
    return origins


def install_cors_middleware(application: FastAPI, configured_origins: str) -> None:
    """Install CORS only for explicitly configured origins; never enable credentials."""
    origins = parse_cors_origins(configured_origins)
    if not origins:
        return
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
        expose_headers=["Idempotency-Replayed", "Retry-After"],
        max_age=600,
    )
