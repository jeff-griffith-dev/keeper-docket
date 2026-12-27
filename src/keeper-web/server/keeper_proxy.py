"""
keeper_proxy.py

Proxies /keeper/* requests from keeper-web to the Keeper staging service
(src/keeper-portable), keeping the browser single-origin.
"""
from __future__ import annotations

import json
import os

import httpx
from flask import Response, request

KEEPER_BASE_URL = os.environ.get("KEEPER_BASE_URL", "http://localhost:3000").rstrip("/")


def _client() -> httpx.Client:
    return httpx.Client(
        base_url=KEEPER_BASE_URL,
        timeout=90.0,  # extraction calls the LLM
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )


def proxy_keeper_request(path: str) -> Response:
    body = request.get_data() or None
    fwd_headers = {}
    dev_user = request.headers.get("X-Dev-User-Id")
    if dev_user:
        fwd_headers["X-Dev-User-Id"] = dev_user
    try:
        with _client() as c:
            upstream = c.request(
                method=request.method,
                url=path,
                headers=fwd_headers or None,
                content=body,
                params=request.args,
            )
        return Response(
            response=upstream.content,
            status=upstream.status_code,
            headers={
                "Content-Type": upstream.headers.get("content-type", "application/json"),
            },
        )
    except httpx.ConnectError:
        return Response(
            response=json.dumps({
                "title": "KEEPER_UNAVAILABLE",
                "detail": f"Cannot reach Keeper at {KEEPER_BASE_URL}. Is run.py running?",
            }),
            status=503,
            mimetype="application/json",
        )
    except httpx.TimeoutException:
        return Response(
            response=json.dumps({
                "title": "KEEPER_TIMEOUT",
                "detail": "Keeper did not respond in time.",
            }),
            status=504,
            mimetype="application/json",
        )
    except Exception as exc:
        return Response(
            response=json.dumps({"title": "PROXY_ERROR", "detail": str(exc)}),
            status=500,
            mimetype="application/json",
        )
