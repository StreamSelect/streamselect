"""When every address of a source fails, the message must say so — and why.

The guide line and the account refresh used to show only the LAST address's
error. A twenty-address DNS outage then read exactly like one dead address,
and the user concluded the alternate addresses were never tried. The cycler
now tallies every failure in the run and ``failure_summary()`` reports the
count and the grouped causes; both paths surface that line.
"""

from __future__ import annotations

import asyncio
from urllib.error import HTTPError, URLError

import aiohttp
import pytest

from streamselect.core.database import ProviderDB
from streamselect.core.epg_manager import EpgManager
from streamselect.core.models import Provider, ProviderURL
from streamselect.core.url_cycle import UrlCycler
from tests.conftest import wire_epg_manager_skeleton

HOSTS = ("http://a.example", "http://b.example", "http://c.example")
DNS = "Temporary failure in name resolution"


def _model(hosts=HOSTS) -> Provider:
    return Provider(id="p1", name="T", type="xtream", url=hosts[0],
                    urls=[ProviderURL(url=h) for h in hosts],
                    username="u", password="pw")


# --- the summary itself ----------------------------------------------------

def test_summary_counts_every_address_and_groups_causes():
    c = UrlCycler(_model(), "op")
    c.record_failure(HOSTS[0], f"<urlopen error [Errno -3] {DNS}>")
    c.record_failure(HOSTS[1], "Cannot connect to host b.example:80 [No address associated with hostname]")
    c.record_failure(HOSTS[2], "HTTP Error 403: Forbidden", status=403)

    s = c.failure_summary()
    assert s.startswith("All 3 addresses failed"), s
    assert "2 couldn't be looked up (DNS" in s, s
    assert "1 refused (HTTP 403)" in s, s


def test_status_decides_http_even_when_the_port_looks_like_a_code():
    """A host on port 8403 with a DNS failure is DNS, not a 403 refusal."""
    c = UrlCycler(_model(), "op")
    c.record_failure(HOSTS[0], f"Cannot connect to host a.example:8403 [{DNS}]")
    c.record_failure(HOSTS[1], "")  # asyncio.TimeoutError stringifies to ""
    s = c.failure_summary()
    assert "refused" not in s, s
    assert "1 couldn't be looked up" in s and "1 timed out" in s, s


def test_one_address_keeps_its_own_error_and_none_says_nothing():
    c = UrlCycler(_model(), "op")
    assert c.failure_summary() == ""
    c.record_failure(HOSTS[0], "boom")
    assert c.failure_summary() == "boom"


# --- the guide fetch -------------------------------------------------------

def test_guide_failure_names_all_addresses_not_the_last_one(db, monkeypatch):
    import streamselect.core.epg_fetch as mod

    with db.session_scope() as s:
        s.add(ProviderDB(id="p1", name="T", type="xtream", url=HOSTS[0],
                         username="u", password="pw",
                         urls=[{"url": h, "priority": i, "is_active": True}
                               for i, h in enumerate(HOSTS)]))

    def fake_parse(url, timeout=180, on_progress=None):
        if url.startswith(HOSTS[0]):
            raise HTTPError(url, 403, "Forbidden", {}, None)
        raise URLError(OSError(-3, DNS))

    monkeypatch.setattr(mod, "parse_xmltv_url", fake_parse)
    mgr = EpgManager.__new__(EpgManager)
    wire_epg_manager_skeleton(mgr, db)

    with pytest.raises(RuntimeError) as exc:
        mgr._resolve_and_fetch_guide("p1", "T", on_parse_progress=lambda n: None)
    msg = str(exc.value)
    assert msg.startswith("All 3 addresses failed"), msg
    assert "2 couldn't be looked up" in msg and "1 refused (HTTP 403)" in msg, msg


# --- the account refresh ---------------------------------------------------

class _FailingSession:
    """Stands in for aiohttp.ClientSession: every request fails to resolve."""

    def __init__(self, *a, **kw):
        pass

    def get(self, url, **kw):
        class _Ctx:
            async def __aenter__(self_inner):
                raise aiohttp.ClientConnectionError(
                    f"Cannot connect to host x:80 ssl:default [{DNS}]")

            async def __aexit__(self_inner, *exc):
                return False
        return _Ctx()

    async def close(self):
        pass


def test_account_refresh_reports_dns_for_every_address(monkeypatch):
    """Before: XtreamAPI swallowed the connection error, every host was
    recorded as "empty response", and the editor said "No response from
    source"."""
    from streamselect.providers.xtream import XtreamProvider

    monkeypatch.setattr(aiohttp, "ClientSession", _FailingSession)
    model = _model()
    with pytest.raises(RuntimeError) as exc:
        asyncio.run(XtreamProvider().fetch_account_info(model))
    msg = str(exc.value)
    assert msg.startswith("All 3 addresses failed"), msg
    assert "3 couldn't be looked up" in msg, msg
    assert all(u.last_error and DNS in u.last_error for u in model.urls), (
        "each host must record its real cause, not 'empty response'"
    )


# --- a refused login says so (2026-12-27: a wrong password read "HTTP 513") ---

def _cycled(*failures):
    c = UrlCycler(_model(), "op")
    for host, (error, status) in zip(HOSTS, failures):
        c.record_failure(host, error, status=status)
    return c


def test_when_every_address_that_answers_refuses_the_login_is_named_first():
    model = _cycled((f"[{DNS}]", None), ("513, url='http://b.example/?password=pw'", 513), ("x", 403))
    says = model.login_failure()
    assert says.startswith("The source refused this login. Check the username and password.")
    assert "1 couldn't be looked up" in says and "403, 513" in says, "the numbers stay as a detail"


def test_one_refusing_address_does_not_show_the_login():
    says = _cycled(("513, message='', url='http://a.example/?password=pw'", 513)).login_failure()
    assert "refused this login" in says and "HTTP 513" in says and "password=" not in says


@pytest.mark.parametrize("failures", [
    [(f"[{DNS}]", None), ("", None)],                 # nothing answered
    [("x", 403), ("x", 500)],                         # one is a broken server
    [("x", 429), ("x", 429)],                         # asked too often
])
def test_other_failures_do_not_blame_the_login(failures):
    c = _cycled(*failures)
    assert c.login_failure() == c.failure_summary()
