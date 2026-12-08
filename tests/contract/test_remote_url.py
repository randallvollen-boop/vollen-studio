from __future__ import annotations

import pytest

from studio_mac.config import validate_comfy_url
from studio_mac.errors import StudioMacError


# --------------------------------------------------------------------------
# the picture service: the host policy
# --------------------------------------------------------------------------
#
# The picture service may be on this Mac, on the operator's own network
# or - only when the operator says so in the environment - in the world.


@pytest.mark.parametrize(
    "url",
    [
        # This Mac.
        "http://127.0.0.1:8188",
        "http://localhost:8188",
        "http://[::1]:8188",
        # A home network.
        "http://10.0.1.5:8188",
        "http://10.0.0.4:8188",
        "http://172.16.3.9:8188",
        # Tailscale.
        "http://100.64.0.1:8188",
        "https://studio.example.ts.net",
        # The unique local addresses of IPv6.
        "http://[fd00::1]:8188",
        "http://[fc00::1]:8188",
    ],
)
def test_the_private_hosts_are_accepted(url: str) -> None:
    assert validate_comfy_url(url) == url.rstrip("/")


@pytest.mark.parametrize(
    "url",
    [
        # A public host is refused by default.
        "http://example.com:8188",
        "https://example.com",
        "https://203.0.113.7:8188",
        # A tailnet name must carry https.
        "http://studio.example.ts.net",
        # Credentials and fragments are never allowed.
        "http://user:pass@10.0.1.5:8188",
        "http://10.0.1.5:8188#frag",
        # Only http and https.
        "ftp://10.0.1.5:8188",
        "ws://10.0.1.5:8188",
    ],
)
def test_the_public_and_the_broken_hosts_are_refused(url: str) -> None:
    with pytest.raises(StudioMacError) as caught:
        validate_comfy_url(url)
    assert caught.value.code == "invalid_request"


def test_a_public_host_is_accepted_with_the_switch_and_https() -> None:
    assert (
        validate_comfy_url("https://example.com:8188", allow_public=True)
        == "https://example.com:8188"
    )


def test_a_public_host_over_http_is_refused_even_with_the_switch() -> None:
    with pytest.raises(StudioMacError):
        validate_comfy_url("http://example.com:8188", allow_public=True)


def test_a_path_in_front_of_the_routes_is_kept() -> None:
    """A proxy may put ComfyUI behind a path. The path is kept."""

    assert (
        validate_comfy_url("http://10.0.1.5:8188/comfy")
        == "http://10.0.1.5:8188/comfy"
    )


def test_a_private_name_is_accepted_when_it_answers_inside() -> None:
    def resolver(host: str) -> list[str]:
        return ["10.0.1.5"]

    assert (
        validate_comfy_url("http://comfy.local:8188", resolver=resolver)
        == "http://comfy.local:8188"
    )


def test_a_private_name_is_refused_when_it_answers_outside() -> None:
    def resolver(host: str) -> list[str]:
        return ["203.0.113.7"]

    with pytest.raises(StudioMacError):
        validate_comfy_url("http://comfy.local:8188", resolver=resolver)


def test_a_private_name_that_answers_in_two_places_is_refused() -> None:
    def resolver(host: str) -> list[str]:
        return ["10.0.1.5", "203.0.113.7"]

    with pytest.raises(StudioMacError):
        validate_comfy_url("http://comfy.local:8188", resolver=resolver)


def test_a_private_name_that_does_not_answer_is_refused() -> None:
    def resolver(host: str) -> list[str]:
        return []

    with pytest.raises(StudioMacError):
        validate_comfy_url("http://comfy.local:8188", resolver=resolver)


def test_a_single_label_name_is_a_private_name() -> None:
    """A name without a dot is the machine next to this one."""

    def resolver(host: str) -> list[str]:
        return ["10.0.1.5"]

    assert (
        validate_comfy_url("http://comfy:8188", resolver=resolver)
        == "http://comfy:8188"
    )


def test_the_address_is_canonicalised() -> None:
    """The address is kept as it was written, without the last slash."""

    assert validate_comfy_url("http://10.0.1.5:8188/") == "http://10.0.1.5:8188"


def test_an_empty_address_is_refused() -> None:
    with pytest.raises(StudioMacError):
        validate_comfy_url("")
