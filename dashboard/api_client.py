"""Thin client the dashboard uses to talk to the FastAPI backend. All processing happens in the API."""
from __future__ import annotations

import os

import httpx

API_URL = os.getenv("LEDGER_API_URL", "http://localhost:8000").rstrip("/")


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


def _client(timeout: float = 30) -> httpx.Client:
    return httpx.Client(base_url=API_URL, timeout=timeout)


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
        with httpx.Client(base_url=API_URL, timeout=3) as c:
            return c.get("/health").status_code == 200
    except httpx.HTTPError:
        return False
