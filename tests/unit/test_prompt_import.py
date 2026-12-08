"""Prompt import: address safety, page reading and the plain scan (no network)."""
from __future__ import annotations

import asyncio

import pytest

from studio_mac import prompt_import as pi
from studio_mac.errors import StudioMacError


@pytest.mark.parametrize("url", ["ftp://x.com/a", "file:///etc/passwd", "javascript:alert(1)", "http://user:pw@x.com/"])
def test_only_plain_web_addresses_are_taken(url):
    with pytest.raises(StudioMacError):
        pi.check_url(url)


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", ".".join(["192", "168", "1", "245"]), "100.64.0.103", "169.254.1.1", "::1", "::ffff:127.0.0.1"])
def test_private_loopback_and_tailnet_addresses_are_not_public(address):
    assert pi._public(address) is False


def test_a_public_address_is_public():
    assert pi._public("93.184.216.34") is True


def test_a_host_that_resolves_to_this_mac_is_refused(monkeypatch):
    monkeypatch.setattr(pi.socket, "getaddrinfo", lambda host, port: [(None, None, None, None, ("127.0.0.1", 0))])
    with pytest.raises(StudioMacError):
        asyncio.run(pi._check_host("sneaky.example"))


def test_the_scan_finds_prompts_and_skips_scripts_and_short_lines():
    html = """<html><head><script>var prompt = "a long script string that is not a prompt at all";</script></head>
    <body><nav>Home About Contact</nav>
    <p>A lighthouse on a cliff at dusk, waves crashing, cinematic light, 35mm film.</p>
    <li>Short item</li>
    <pre>A cosy reading nook with a window seat, rain outside, warm lamp light.</pre>
    <p>A lighthouse on a cliff at dusk, waves crashing, cinematic light, 35mm film.</p></body></html>"""
    found = pi.scan(pi.page_blocks(html))
    prompts = [c.prompt for c in found]
    assert prompts == [
        "A lighthouse on a cliff at dusk, waves crashing, cinematic light, 35mm film.",
        "A cosy reading nook with a window seat, rain outside, warm lamp light.",
    ]
    assert all(c.name for c in found)


def test_json_pages_are_read_too():
    blocks = pi.page_blocks('{"items": [{"prompt": "A red fox in fresh snow, morning light, telephoto lens."}]}')
    assert pi.scan(blocks)[0].prompt.startswith("A red fox")


def test_an_operator_listed_host_may_be_on_the_tailnet(monkeypatch, tmp_path):
    # The hosts are read from the runtime file of this Mac: the test gives
    # it a folder of its own, so that the file of the operator is not read.
    monkeypatch.setenv("STUDIO_MAC_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("STUDIO_MAC_IMPORT_ALLOW_HOSTS", "my-site.tail1234.ts.net, other.example")
    monkeypatch.setattr(pi.socket, "getaddrinfo", lambda host, port: [(None, None, None, None, ("100.64.0.2", 0))])
    asyncio.run(pi._check_host("My-Site.tail1234.ts.net"))      # listed: allowed
    with pytest.raises(StudioMacError):
        asyncio.run(pi._check_host("not-listed.tail1234.ts.net"))


def test_a_missing_or_garbled_runtime_file_keeps_the_environment(monkeypatch, tmp_path):
    """A broken local runtime file never stops an import from being checked."""

    monkeypatch.setenv("STUDIO_MAC_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("STUDIO_MAC_IMPORT_ALLOW_HOSTS", "old.example")
    assert pi.allowed_hosts() == {"old.example"}
    (tmp_path / "connectors.env").write_bytes(b"\xff\xfe\x00")
    assert pi.allowed_hosts() == {"old.example"}


def test_robots_txt_is_never_fetched():
    import inspect
    assert "robots" not in inspect.getsource(pi.fetch_page)


def test_the_connection_is_pinned_to_the_checked_address(monkeypatch):
    # A rebinding DNS server answers public first, private second: the second
    # lookup must never happen, the checked address is used for the connection.
    answers = iter([[(None, None, None, None, ("93.184.215.14", 0))],
                    [(None, None, None, None, ("127.0.0.1", 0))]])
    monkeypatch.setattr(pi.socket, "getaddrinfo", lambda host, port: next(answers))
    address = asyncio.run(pi._check_host("rebind.example"))
    url, headers, extensions = pi._pinned("https://rebind.example:8443/a?b=1", address)
    assert url == "https://93.184.215.14:8443/a?b=1"
    assert headers == {"Host": "rebind.example:8443"}
    assert extensions == {"sni_hostname": "rebind.example"}
    assert pi._pinned("https://mine.example/x", None) == ("https://mine.example/x", {}, {})
