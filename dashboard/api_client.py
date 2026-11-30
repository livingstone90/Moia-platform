"""Thin client the dashboard uses to talk to the FastAPI backend. All processing happens in the API.

If LEDGER_API_URL is set (docker compose, or a separately deployed API) requests go over HTTP.
If it is not set, the API runs inside this process instead (FastAPI TestClient), so the dashboard
works on its own, e.g. on Streamlit Community Cloud.
"""
from __future__ import annotations

import os
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

import httpx

API_URL = (os.getenv("LEDGER_API_URL") or "").rstrip("/")
EMBEDDED = not API_URL
if EMBEDDED:
    API_URL = "embedded (in-process)"

_embedded_client = None
_embedded_lock = threading.Lock()


def _embedded():
    """Start the API in-process once and reuse it for every request."""
    global _embedded_client
    with _embedded_lock:
        if _embedded_client is None:
            root = str(Path(__file__).resolve().parents[1])
            if root not in sys.path:
                sys.path.insert(0, root)
            from fastapi.testclient import TestClient

            from ledger.api.main import create_app

            client = TestClient(create_app(), raise_server_exceptions=False)
            client.__enter__()  # runs the app's startup: database tables and synthetic seed data
            _embedded_client = client
        return _embedded_client


class APIError(RuntimeError):
    pass


def _check(r: httpx.Response):
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise APIError(f"{r.status_code}: {detail}")
    return r


@contextmanager
def _client(timeout: float = 30):
    if EMBEDDED:
        yield _embedded()
        return
    with httpx.Client(base_url=API_URL, timeout=timeout) as c:
        yield c


def get(path: str, **params):
    with _client() as c:
        return _check(c.get(path, params=params)).json()


def get_text(path: str, **params) -> str:
    with _client() as c:
        return _check(c.get(path, params=params)).text


def get_bytes(path: str) -> bytes:
    with _client() as c:
        return _check(c.get(path)).content


def post_json(path: str, body: dict, timeout: float = 180):
    with _client(timeout) as c:
        return _check(c.post(path, json=body)).json()


def post_file(path: str, field: str, filename: str, data: bytes, mime: str, form: dict, timeout: float = 300):
    with _client(timeout) as c:
        return _check(c.post(path, data=form, files={field: (filename, data, mime)})).json()


def post_files(path: str, field: str, files: list[tuple[str, bytes, str]], form: dict, timeout: float = 300):
    with _client(timeout) as c:
        return _check(c.post(path, data=form, files=[(field, f) for f in files])).json()


def post_form(path: str, form: dict):
    with _client() as c:
        return _check(c.post(path, data=form)).json()


def healthy() -> bool:
    try:
        if EMBEDDED:
            return _embedded().get("/health").status_code == 200
        with httpx.Client(base_url=API_URL, timeout=3) as c:
            return c.get("/health").status_code == 200
    except httpx.HTTPError:
        return False
