import json
import sys
from io import BytesIO
from urllib.request import ProxyHandler

import pytest

from btcintel import check_feeds


def healthy():
    return {"mode": "binance", "price": 100_000, "book_synced": True, "feeds": [
        {"name": name, "connected": True, "age_ms": max_age, "msgs": 1}
        for name, max_age in check_feeds.MAX_AGE_MS.items()
    ]}


def test_requires_real_mode_and_synchronized_book():
    health = healthy()
    assert check_feeds.check_health(health) == []
    health["book_synced"] = False
    assert check_feeds.check_health(health) == ["libro: sin sincronizar"]
    health["mode"] = "sim"
    assert check_feeds.check_health(health) == ["el servidor debe estar en modo binance"]


@pytest.mark.parametrize("age", [None, -1, 30_001, True])
def test_stale_bybit_is_pending(age):
    health = healthy()
    next(feed for feed in health["feeds"] if feed["name"] == "bybit_liq")["age_ms"] = age
    assert check_feeds.check_health(health) == ["bybit_liq: sin mensajes recientes"]


def test_cli_uses_loopback_without_proxy_or_redirect(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["check_feeds"])
    monkeypatch.setenv("BTCI_PORT", "9123")
    monkeypatch.setenv("BTCI_HOST", "192.0.2.1")
    monkeypatch.setenv("BTCI_ACCESS_TOKEN", "test-token")

    class Opener:
        def open(self, request, timeout):
            assert request.full_url == "http://127.0.0.1:9123/api/health"
            assert request.get_header("Cookie") == "btci=test-token"
            return BytesIO(json.dumps(healthy()).encode())

    def build_opener(proxy, redirect):
        assert isinstance(proxy, ProxyHandler) and proxy.proxies == {}
        assert redirect.redirect_request(None, None, 302, "", {}, "http://192.0.2.1") is None
        return Opener()

    monkeypatch.setattr(check_feeds, "build_opener", build_opener)
    assert check_feeds.main() == 0
    output = capsys.readouterr().out
    assert "test-token" not in output
    assert "no confirma la suscripción" in output
