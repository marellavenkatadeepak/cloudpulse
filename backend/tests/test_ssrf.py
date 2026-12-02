"""SSRF protection tests."""
from __future__ import annotations

import ipaddress

import pytest

from app import ssrf

PUBLIC = (ipaddress.ip_address("93.184.216.34"),)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://127.0.0.1:8080/admin",
        "http://10.0.0.5/",
        "http://172.16.4.2/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://localhost/",
        "http://app.local/",
        "http://metadata.google.internal/",
        "http://user:pass@example.com/",
        "ftp://example.com/",
        "file:///etc/passwd",
    ],
)
def test_unsafe_targets_are_rejected(url):
    with pytest.raises(ssrf.SSRFError):
        ssrf.validate_url(url)


def test_public_target_is_allowed(monkeypatch):
    monkeypatch.setattr(ssrf, "resolve_host", lambda hostname, port: PUBLIC)
    target = ssrf.validate_url("https://example.com/health")
    assert target.hostname == "example.com"
    assert target.port == 443
    assert target.addresses == PUBLIC


def test_private_resolution_is_rejected(monkeypatch):
    monkeypatch.setattr(ssrf, "resolve_host", lambda hostname, port: (ipaddress.ip_address("10.1.2.3"),))
    with pytest.raises(ssrf.SSRFError):
        ssrf.validate_url("https://internal.example.com/")


def test_any_private_answer_among_public_answers_is_rejected(monkeypatch):
    monkeypatch.setattr(
        ssrf,
        "resolve_host",
        lambda hostname, port: (ipaddress.ip_address("93.184.216.34"), ipaddress.ip_address("192.168.0.10")),
    )
    with pytest.raises(ssrf.SSRFError):
        ssrf.validate_url("https://mixed.example.com/")


def test_ipv4_mapped_loopback_is_rejected():
    with pytest.raises(ssrf.SSRFError):
        ssrf.validate_url("http://[::ffff:127.0.0.1]/")


def test_embedded_credentials_rejected(monkeypatch):
    monkeypatch.setattr(ssrf, "resolve_host", lambda hostname, port: PUBLIC)
    with pytest.raises(ssrf.SSRFError):
        ssrf.validate_url("https://admin:secret@example.com/")
