"""Safe HTTP: the address checks and the pinned connection.

Every outbound call this product makes to an address it was given goes
through this module. The rules are the same for all of them:

* the address is ``https`` and carries no user name and no password, except
  that an explicitly private provider may use ``http`` when every resolved
  address is on a private network;
* the host is resolved at the moment of the request, and every address
  it resolves to is looked at;
* an address that is private, loopback, link-local, multicast,
  reserved, unspecified, inside the tailnet range or the metadata
  address of a cloud is refused - unless the operator said that this
  one provider may live on a private network;
* the connection goes to one of the checked addresses, and the real
  host name is kept for the ``Host`` header and for the TLS
  certificate, so that the provider still sees the name it expects.

A second DNS answer can therefore never swap in an address that was
not checked. The name is resolved again for every request: an answer
is never remembered, and a redirect is never followed.

The primitives live here so that the picture import and the declarative
providers share one set of rules.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Mapping
from urllib.parse import urlsplit, urlunsplit

import httpx

#: Tailscale's CGNAT range: a tailnet host is not "the public web".
TAILNET = ipaddress.ip_network("100.64.0.0/10")

PRIVATE_V4 = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    TAILNET,
)
PRIVATE_V6 = (
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("::1/128"),
)

#: The address a cloud service asks a machine about itself.
METADATA_ADDRESS = "169.254.169.254"

#: The longest address that may be looked at.
_MAX_ADDRESS_CHARS = 64

#: The largest ordinary provider answer buffered in memory. Media downloads
#: use ``pinned_stream`` and their operation-specific cap instead.
DEFAULT_MAX_RESPONSE_BYTES = 32 * 1024 * 1024


class UnsafeTarget(Exception):
    """The address may not be reached.

    ``kind`` says why, so that the caller may say something plain to the
    operator: ``not_found`` when the name could not be resolved at all,
    ``unsafe`` when it resolved to an address that may not be reached,
    ``scheme`` when the address is not https, and ``userinfo`` when it
    carries a user name or a password.
    """

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message


class ResponseTooLarge(httpx.HTTPError):
    """A provider answer exceeded the caller's explicit memory cap."""


def is_public_address(address: str) -> bool:
    """Whether an address is on the public internet.

    A private address, a loopback address, a link-local address (the
    metadata address of a cloud is one), a multicast address, a
    reserved address, an unspecified address, a tailnet address and an
    IPv4 address written as an IPv6 one are all refused.
    """

    text = str(address or "").strip()
    if not text or len(text) > _MAX_ADDRESS_CHARS:
        return False
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if str(ip) == METADATA_ADDRESS:
        return False
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or ip in TAILNET
    )


def check_scheme(url: str, *, allow_private: bool = False) -> str:
    """The host of an allowed address that carries no user name.

    Public providers are HTTPS-only. Plain HTTP is considered only for an
    explicitly private provider; :func:`resolve_checked` then additionally
    proves that every answer is a private-network address.
    """

    parts = urlsplit(str(url or ""))
    scheme = parts.scheme.lower()
    if scheme != "https" and not (scheme == "http" and allow_private):
        raise UnsafeTarget("scheme", "the address scheme is not allowed")
    if not parts.hostname:
        raise UnsafeTarget("scheme", "the address has no host")
    try:
        parts.port
    except ValueError as exc:
        raise UnsafeTarget("scheme", "the address has an invalid port") from exc
    if parts.username is not None or parts.password is not None:
        raise UnsafeTarget("userinfo", "the address carries a user name")
    return parts.hostname


def is_private_network_address(address: str) -> bool:
    """Whether plain HTTP may be used to this address.

    This is deliberately narrower than "not public": multicast,
    unspecified and otherwise reserved addresses are not private networks.
    IPv4-mapped IPv6 addresses are judged by their IPv4 value.
    """

    try:
        ip = ipaddress.ip_address(str(address or "").strip())
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    networks = PRIVATE_V4 if isinstance(ip, ipaddress.IPv4Address) else PRIVATE_V6
    return any(ip in network for network in networks)


async def resolve_checked(
    host: str, *, allow_private: bool = False, require_private: bool = False
) -> str:
    """The address the connection must use, after every answer was read.

    Every address the host resolves to is looked at: one private answer
    among public ones is refused as well, because the connection may
    land on the second answer and not on the first.

    With ``allow_private`` the private addresses are allowed, but the
    name is still resolved and the answer is still pinned: the switch
    says that a private target is allowed, not that any target is.
    """

    name = str(host or "").strip().rstrip(".")
    if not name:
        raise UnsafeTarget("not_found", "the host has no name")
    try:
        infos = await asyncio.to_thread(socket.getaddrinfo, name, None)
    except OSError as exc:
        raise UnsafeTarget("not_found", "the host could not be found") from exc
    addresses = sorted(
        {str(info[4][0]) for info in infos},
        key=lambda address: (":" in address, address),
    )
    if not addresses:
        raise UnsafeTarget("not_found", "the host could not be found")
    for address in addresses:
        try:
            ipaddress.ip_address(address)
        except ValueError as exc:
            raise UnsafeTarget("unsafe", "the host returned an invalid address") from exc
        if require_private:
            if not is_private_network_address(address):
                raise UnsafeTarget(
                    "unsafe", "plain http is limited to private network addresses"
                )
        elif not allow_private:
            if not is_public_address(address):
                raise UnsafeTarget(
                    "unsafe", "the host resolves to an address that is not public"
                )
    return addresses[0]


def pinned_target(
    url: str, address: str | None
) -> tuple[str, dict[str, str], dict[str, str]]:
    """(url, headers, extensions) that connect to the checked address.

    The real host name is kept for the ``Host`` header and for the TLS
    certificate, so that the provider still sees the name it expects
    and the certificate is still checked against that name.
    """

    if address is None:
        return url, {}, {}
    parts = urlsplit(url)
    host = f"[{address}]" if ":" in address else address
    netloc = host + (f":{parts.port}" if parts.port else "")
    pinned = urlunsplit((parts.scheme, netloc, parts.path or "/", parts.query, ""))
    extensions = {"sni_hostname": parts.hostname} if parts.scheme == "https" else {}
    return pinned, {"Host": parts.netloc.rsplit("@", 1)[-1]}, extensions


def request_timeout(timeout_s: float) -> httpx.Timeout:
    """The timeouts of one request, taken from the patience of the provider.

    The connect and the pool wait are short: a name that does not answer
    is a broken provider, not a slow one.
    """

    try:
        total = float(timeout_s)
    except (TypeError, ValueError):
        total = 60.0
    total = max(1.0, total)
    connect = max(1.0, min(30.0, total))
    return httpx.Timeout(connect=connect, read=total, write=total, pool=connect)


def _merge(extra: Mapping[str, str], headers: Mapping[str, str] | None) -> dict[str, str]:
    sent = {str(name): str(value) for name, value in (headers or {}).items()}
    for name, value in extra.items():
        # The checked host is authoritative. A caller or a custom manifest
        # may not replace it after DNS validation and pinning.
        lowered = str(name).lower()
        for existing in tuple(sent):
            if existing.lower() == lowered:
                sent.pop(existing)
        sent[str(name)] = str(value)
    return sent


def _body_arguments(
    json_body: Any = None,
    *,
    content: bytes | str | None = None,
    data: Any = None,
    files: Any = None,
) -> dict[str, Any]:
    """The body of one request, as httpx wants it.

    Only the parts that are really there are given to httpx: a request
    with no body of its own sends no body, and a request with a
    multipart body never carries a JSON body as well.
    """

    body: dict[str, Any] = {}
    if json_body is not None:
        body["json"] = json_body
    if content is not None:
        body["content"] = content
    if data is not None:
        body["data"] = data
    if files is not None:
        body["files"] = files
    return body


async def pinned_send(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    json_body: Any = None,
    content: bytes | str | None = None,
    data: Any = None,
    files: Any = None,
    timeout_s: float = 60.0,
    allow_private: bool = False,
    max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
) -> httpx.Response:
    """One request, checked and pinned.

    The name is resolved again for every request, and the connection
    goes to the address that was checked. A redirect is never followed.
    """

    limit = max(1, int(max_response_bytes))
    async with pinned_stream(
        client,
        method,
        url,
        headers=headers,
        json_body=json_body,
        content=content,
        data=data,
        files=files,
        timeout_s=timeout_s,
        allow_private=allow_private,
    ) as response:
        declared = response.headers.get("content-length")
        if declared is not None:
            try:
                declared_bytes = int(declared)
            except (TypeError, ValueError) as exc:
                raise ResponseTooLarge(
                    "provider response had an invalid length"
                ) from exc
            if declared_bytes < 0 or declared_bytes > limit:
                raise ResponseTooLarge(
                    "provider response exceeded its size limit"
                )
        chunks: list[bytes] = []
        total = 0
        async for chunk in response.aiter_bytes():
            total += len(chunk)
            if total > limit:
                raise ResponseTooLarge(
                    "provider response exceeded its size limit"
                )
            chunks.append(chunk)
        # The body is already decoded: drop the headers that describe the
        # wire form, or httpx would try to decompress it a second time.
        kept = [
            (name, value)
            for name, value in response.headers.multi_items()
            if name.lower()
            not in ("content-encoding", "content-length", "transfer-encoding")
        ]
        return httpx.Response(
            response.status_code,
            headers=kept,
            content=b"".join(chunks),
            request=response.request,
            extensions=dict(response.extensions),
        )


@asynccontextmanager
async def pinned_stream(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    headers: Mapping[str, str] | None = None,
    json_body: Any = None,
    content: bytes | str | None = None,
    data: Any = None,
    files: Any = None,
    timeout_s: float = 60.0,
    allow_private: bool = False,
) -> AsyncIterator[httpx.Response]:
    """One streamed request, checked and pinned.

    The same rules as :func:`pinned_send`. The body is not read here:
    the caller reads it as it comes, and stops when it has enough.
    """

    parts = urlsplit(url)
    host = check_scheme(url, allow_private=allow_private)
    address = await resolve_checked(
        host,
        allow_private=allow_private,
        require_private=parts.scheme.lower() == "http",
    )
    target, extra, extensions = pinned_target(url, address)
    async with client.stream(
        method,
        target,
        headers=_merge(extra, headers),
        timeout=request_timeout(timeout_s),
        follow_redirects=False,
        extensions=extensions,
        **_body_arguments(json_body, content=content, data=data, files=files),
    ) as response:
        yield response
