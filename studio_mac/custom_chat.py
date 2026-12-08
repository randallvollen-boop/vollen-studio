"""The custom chat service: any service that speaks the OpenAI chat format.

The operator gives an address and, when the service wants one, a key. The
models of the service are read from the service itself, and they are the
only models the Advisor and Describe may use with it: nothing is typed in
and nothing is guessed.

The service may be anywhere. A cloud service that speaks the OpenAI chat
format is one of them, and so is a program on this Mac or on another
computer at home - Ollama, LM Studio, or anything else that answers the
same way.

Plain HTTP is only for an address at home: the loopback, the private
networks of the house, a name that ends in ``.local`` and the tailnet.
Anywhere else the words of a prompt would travel in the clear, so the
address has to be one that carries https.

The key of the service lives in the keystore, under one account, and it
never comes back: it goes out as a bearer token and nowhere else. The
name the key route knows this service by is ``custom_chat``.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Any, Mapping
from urllib.parse import urlsplit, urlunsplit

import httpx

from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import CUSTOM_MODEL_ID
from studio_mac.safe_http import ResponseTooLarge, UnsafeTarget, pinned_send

#: The name the Advisor and Describe know this service by.
PROVIDER_ID = "custom"

#: The name the key of this service lives under.
ACCOUNT = "CUSTOM_CHAT_API_KEY"

#: How long the list of models may take.
TIMEOUT_S = 10.0

#: The most an answer of a model list may weigh in memory.
ANSWER_BYTES = 256 * 1024

#: The most models that are kept.
MAX_MODELS = 200

#: What the operator is told when a model has to see pictures. Nothing
#: can tell which models of a service can: the service itself does not
#: say, so the Mac says it in plain words and names a few examples.
VISION_NOTE = (
    "Pick a model that can see pictures (for example llava, qwen2.5-vl, gemma3)."
)

#: The private networks of a house.
HOME_V4 = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)

#: The private networks of a house, in the other family.
HOME_V6 = (ipaddress.ip_network("fc00::/7"),)

#: The tailnet of Tailscale: a computer of the house that is not at home.
TAILNET = ipaddress.ip_network("100.64.0.0/10")


@dataclass(frozen=True, slots=True)
class CustomChat:
    """The custom service, as the operator left it.

    The address is the one that was given. The models are the ones the
    service published the last time they were read: they are kept so
    that the screen may show them as chips without asking again.
    """

    base_url: str = ""
    models: tuple[str, ...] = ()


def chat_of(preferences: Any) -> CustomChat:
    """The custom service, as the preferences hold it.

    A Mac without the setting has no custom service: the address is
    empty and there are no models.
    """

    stored = getattr(preferences, "custom_chat", None)
    base = str(getattr(stored, "base_url", "") or "")
    models = getattr(stored, "models_cached", ()) or ()
    return CustomChat(
        base_url=base,
        models=tuple(str(item) for item in models),
    )


def is_home_host(host: str) -> bool:
    """Whether this host is at home.

    At home means: the loopback of this Mac, a private network of the
    house, a name that ends in ``.local``, and the tailnet of Tailscale.
    """

    name = str(host or "").strip().rstrip(".").lower()
    if not name:
        return False
    if name == "localhost" or name.endswith(".localhost"):
        return True
    if name.endswith(".local") or name.endswith(".ts.net"):
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if isinstance(address, ipaddress.IPv4Address):
        return (
            address.is_loopback
            or address in TAILNET
            or any(address in network for network in HOME_V4)
        )
    return address.is_loopback or any(address in network for network in HOME_V6)


def at_home(base_url: str) -> bool:
    """Whether the address of the service is at home."""

    parts = urlsplit(str(base_url or ""))
    return is_home_host(parts.hostname or "")


def _host_of(address: str) -> str:
    """The host of an address that has no scheme yet."""

    name = str(address or "").strip().split("/", 1)[0]
    if name.startswith("["):
        end = name.find("]")
        return name[1:end] if end > 0 else name
    # One colon is a port; more than one is an IPv6 address.
    return name.rsplit(":", 1)[0] if name.count(":") == 1 else name


def clean_base_url(text: str) -> str:
    """The address of the service, as it is kept.

    A scheme is added when the operator left it out: http for an address
    at home, https for any other. An address with no path of its own
    gets the ``/v1`` that the OpenAI chat format uses.

    Plain HTTP is only for an address at home. Anywhere else the words of
    a prompt would travel in the clear, so the address has to carry
    https.
    """

    raw = str(text or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        scheme = "http" if is_home_host(_host_of(raw)) else "https"
        raw = scheme + "://" + raw
    parts = urlsplit(raw)
    if parts.scheme.lower() not in ("http", "https"):
        raise ValueError("That address may not be used.")
    if not parts.hostname:
        raise ValueError("That is not an address.")
    try:
        parts.port
    except ValueError as exc:
        raise ValueError("That address has an invalid port.") from exc
    if parts.username is not None or parts.password is not None:
        raise ValueError("An address may not carry a user name.")
    if parts.query or parts.fragment:
        raise ValueError("An address may not carry a query.")
    if parts.scheme.lower() == "http" and not is_home_host(parts.hostname):
        raise ValueError(
            "Plain HTTP is only for an address at home. Use https."
        )
    path = parts.path.rstrip("/")
    if not path:
        path = "/v1"
    return urlunsplit((parts.scheme.lower(), parts.netloc, path, "", ""))


def models_url(base_url: str) -> str:
    """Where the list of the models of the service is."""

    return str(base_url or "").rstrip("/") + "/models"


def chat_url(base_url: str) -> str:
    """Where the chat of the service is."""

    return str(base_url or "").rstrip("/") + "/chat/completions"


def parse_models(document: Any, *, secret: str = "") -> list[str]:
    """The models the service published, in the order it published them.

    Two shapes are read: the one of the OpenAI chat format, ``{"data":
    [{"id": ...}]}``, and the one Ollama uses, ``{"models": [{"name":
    ...}]}``. A name that is not a plain name is left out: it would not
    be a model anyone may pick.
    """

    found: list[str] = []
    seen: set[str] = set()
    hidden = str(secret or "")
    for name in _names_of(document):
        if not name or not CUSTOM_MODEL_ID.match(name):
            continue
        # A hostile or broken service may echo the bearer token it just
        # received. It must not turn that token into a model chip, a saved
        # preference, an API answer or a later log line.
        if hidden and hidden in name:
            continue
        if name in seen:
            continue
        seen.add(name)
        found.append(name)
        if len(found) >= MAX_MODELS:
            break
    return found


def _names_of(document: Any) -> list[str]:
    """The names in an answer of a model list."""

    found: list[str] = []
    if not isinstance(document, Mapping):
        return found
    data = document.get("data")
    if isinstance(data, list):
        for item in data:
            if isinstance(item, Mapping) and isinstance(item.get("id"), str):
                found.append(item["id"])
    models = document.get("models")
    if isinstance(models, list):
        for item in models:
            if not isinstance(item, Mapping):
                continue
            name = item.get("name") or item.get("model")
            if isinstance(name, str):
                found.append(name)
    return found


async def fetch_models(
    client: httpx.AsyncClient, base_url: str, key: str = ""
) -> list[str]:
    """The models the service publishes, read from the service itself.

    The address is checked like every other address of this product: a
    name that is not public may only be reached when it is at home, and
    plain HTTP only exists there. The key goes out as a bearer token and
    is never in an answer of this module.
    """

    headers = {"Accept": "application/json"}
    secret = str(key or "").strip()
    if secret:
        headers["Authorization"] = "Bearer " + secret
    try:
        response = await pinned_send(
            client,
            "GET",
            models_url(base_url),
            headers=headers,
            timeout_s=TIMEOUT_S,
            allow_private=at_home(base_url),
            max_response_bytes=ANSWER_BYTES,
        )
    except UnsafeTarget as exc:
        raise StudioMacError(
            "invalid_request",
            "That address may not be reached from this Mac.",
            status=422,
        ) from exc
    except httpx.TimeoutException as exc:
        raise StudioMacError(
            "connector_timeout",
            friendly_message("connector_timeout"),
            status=504,
        ) from exc
    except ResponseTooLarge as exc:
        raise StudioMacError(
            "connector_bad_response",
            friendly_message("connector_bad_response"),
            status=502,
        ) from exc
    except httpx.HTTPError as exc:
        raise StudioMacError(
            "connector_unavailable",
            friendly_message("connector_unavailable"),
            status=409,
        ) from exc
    if response.status_code in (401, 403):
        raise StudioMacError(
            "connector_unauthorized",
            friendly_message("connector_unauthorized"),
            status=502,
        )
    if response.status_code == 404:
        raise StudioMacError(
            "invalid_request",
            "That address has no list of models. Check the address.",
            status=422,
        )
    if response.status_code >= 400:
        raise StudioMacError(
            "connector_bad_response",
            friendly_message("connector_bad_response"),
            status=502,
        )
    try:
        document = response.json()
    except ValueError as exc:
        raise StudioMacError(
            "connector_bad_response",
            friendly_message("connector_bad_response"),
            status=502,
        ) from exc
    return parse_models(document, secret=secret)
