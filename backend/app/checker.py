"""Safe HTTP checks for synthetic monitors."""
from __future__ import annotations

import time
from urllib.parse import urljoin

import httpx

from . import config, ssrf

REDIRECT_STATUSES = {301, 302, 303, 307, 308}
USER_AGENT = "CloudPulse/2.0 (synthetic-monitor; +https://github.com/marellavenkatadeepak/cloudpulse)"


def _is_success(status_code: int, expected_status: int) -> bool:
    if expected_status == 0:
        return 200 <= status_code < 400
    return status_code == expected_status


async def perform_check(
    url: str,
    method: str = "GET",
    expected_status: int = 200,
    timeout: float = 10.0,
    max_redirects: int | None = None,
) -> dict:
    """Perform an SSRF-safe request and return a serialisable check result."""
    method = method.upper()
    if method not in {"GET", "HEAD"}:
        method = "GET"
    limit = config.MAX_REDIRECTS if max_redirects is None else max(0, max_redirects)

    current = url
    redirects = 0
    status_code: int | None = None
    location: str | None = None
    started = time.perf_counter()

    try:
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
        ) as client:
            for hop in range(limit + 1):
                ssrf.validate_url(current)
                async with client.stream(method, current) as response:
                    status_code = response.status_code
                    location = response.headers.get("location")
                if status_code in REDIRECT_STATUSES and location and hop < limit:
                    current = urljoin(current, location)
                    redirects += 1
                    continue
                break
    except ssrf.SSRFError as exc:
        return {
            "ok": False,
            "status_code": None,
            "response_ms": round((time.perf_counter() - started) * 1000, 2),
            "error": str(exc),
            "redirect_count": redirects,
            "final_url": current,
        }
    except httpx.TimeoutException:
        return {
            "ok": False,
            "status_code": None,
            "response_ms": round((time.perf_counter() - started) * 1000, 2),
            "error": f"Request timed out after {timeout:g}s",
            "redirect_count": redirects,
            "final_url": current,
        }
    except httpx.HTTPError as exc:
        return {
            "ok": False,
            "status_code": None,
            "response_ms": round((time.perf_counter() - started) * 1000, 2),
            "error": f"Request failed: {type(exc).__name__}",
            "redirect_count": redirects,
            "final_url": current,
        }
    except Exception as exc:  # noqa: BLE001 - a monitor must never crash the caller
        return {
            "ok": False,
            "status_code": None,
            "response_ms": round((time.perf_counter() - started) * 1000, 2),
            "error": f"Unexpected check error: {type(exc).__name__}",
            "redirect_count": redirects,
            "final_url": current,
        }

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    ok = _is_success(status_code or 0, expected_status)
    error = None if ok else f"Expected HTTP {expected_status or '2xx/3xx'}, received HTTP {status_code}"
    return {
        "ok": ok,
        "status_code": status_code,
        "response_ms": elapsed_ms,
        "error": error,
        "redirect_count": redirects,
        "final_url": current,
    }
