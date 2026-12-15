"""Cliente HTTP com retry e identificação genérica."""
from __future__ import annotations

import time

import httpx

HEADERS = {"User-Agent": "saude-municipal-mvp/0.1 (+coletor de dados abertos)"}


def get(url: str, *, params=None, headers=None, tentativas: int = 3, timeout: float = 60) -> httpx.Response:
    ultimo: Exception | None = None
    for i in range(tentativas):
        try:
            r = httpx.get(url, params=params, headers={**HEADERS, **(headers or {})},
                          timeout=timeout, follow_redirects=True)
            if r.status_code >= 500:
                raise httpx.HTTPStatusError(f"{r.status_code}", request=r.request, response=r)
            r.raise_for_status()
            return r
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            ultimo = exc
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500:
                raise
            time.sleep(2 ** i)
    raise RuntimeError(f"falha ao acessar {url}: {ultimo}")


def get_json(url: str, **kw):
    return get(url, **kw).json()


def post(url: str, *, data=None, headers=None, tentativas: int = 3, timeout: float = 120,
         client: httpx.Client | None = None) -> httpx.Response:
    ultimo: Exception | None = None
    for i in range(tentativas):
        try:
            fn = client.post if client else httpx.post
            r = fn(url, data=data, headers={**HEADERS, **(headers or {})}, timeout=timeout, follow_redirects=True)
            if r.status_code >= 500:
                raise httpx.HTTPStatusError(f"{r.status_code}", request=r.request, response=r)
            r.raise_for_status()
            return r
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            ultimo = exc
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500:
                raise
            time.sleep(2 ** i)
    raise RuntimeError(f"falha ao acessar {url}: {ultimo}")
