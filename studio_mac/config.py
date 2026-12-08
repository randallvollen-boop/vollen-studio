"""Environment-derived settings, the runtime env file and the validators.

Settings are immutable and derived once, at start-up. Secrets arrive as
``SecretStr`` and are never serialized: a public view may only say whether a
key is present.

The runtime env file is the one place the operator may edit by hand. It
carries no secret, it holds one ``NAME=value`` per line, and it is read as
data - never sourced as shell.
"""

from __future__ import annotations

import ipaddress
import os
import re
import secrets
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal, Mapping, Sequence
from urllib.parse import urlsplit

from pydantic import SecretStr

from studio_mac import host
from studio_mac.errors import StudioMacError

#: The label the interface shows instead of the data root path.
DATA_ROOT_LABEL = "Studio Mac data folder"

#: The CGNAT block Tailscale hands out.
TAILNET_IPV4_NETWORK = ipaddress.ip_network("100.64.0.0/10")

#: The unique local addresses of IPv6 (fc00::/7).
ULA_IPV6_NETWORK = ipaddress.ip_network("fc00::/7")

#: The private IPv4 blocks of a home network.
LAN_IPV4_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
)

#: The names that always mean this Mac itself.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

#: The only address this product may listen on.
LOOPBACK_HOST = "127.0.0.1"

#: The header the ComfyUI token is sent in, unless the operator says
#: otherwise.
DEFAULT_COMFY_AUTH_HEADER = "Authorization"

#: The name the ComfyUI token has in the keychain and in the environment.
COMFY_AUTH_TOKEN_ENV = "COMFYUI_AUTH_TOKEN"

#: The switch that lets a public picture service be used. It lives in the
#: environment only: it is never a setting of the screen.
COMFY_ALLOW_PUBLIC_ENV = "STUDIO_MAC_COMFY_ALLOW_PUBLIC"

#: The data root of a Mac: where this product has always kept its data.
#: Every other system has its own place; ``host.default_data_root()``
#: says where that is, and the operator may name any place at all with
#: STUDIO_MAC_DATA_ROOT.
DEFAULT_DATA_ROOT = Path.home() / "Library" / "Application Support" / "ai-stack" / "studio-mac"
DEFAULT_COMFY_URL = "http://127.0.0.1:8188"
DEFAULT_COMFY_OUTPUT_ROOT = Path.home() / "ComfyUI" / "output"
DEFAULT_COMFY_OWNED_OUTPUT_ROOT = DEFAULT_COMFY_OUTPUT_ROOT / "studio-mac"
#: The models folder of ComfyUI: the place the operator's own LoRAs are
#: kept, under the loras subfolder.
DEFAULT_COMFY_MODELS_ROOT = Path.home() / "ComfyUI" / "models"
DEFAULT_PORT = 8190

#: The local render refusal threshold: 8 GiB free.
RENDER_MIN_FREE_BYTES = 8 * 1024 * 1024 * 1024

#: The poll timeout: 1800 seconds, as the existing Mac profile declares.
POLL_TIMEOUT_S = 1800.0

#: The environment variables that may carry a secret.
SECRET_ENV_NAMES = (
    COMFY_AUTH_TOKEN_ENV,
    "MINIMAX_API_KEY",
    "MINIMAX_IMAGE_API_KEY",
    "GEMINI_API_KEY",
    "MODEL_API_KEY",
    "SEEDANCE_API_KEY",
    "XAI_API_KEY",
)

_TRUE_WORDS = frozenset({"1", "true", "yes", "on"})

#: What a header name may look like: the letters, the digits and the few
#: marks the HTTP standard allows.
HEADER_NAME_PATTERN = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")

# --------------------------------------------------------------------------
# the runtime env file
# --------------------------------------------------------------------------

#: The header every runtime env file starts with.
RUNTIME_ENV_HEADER = (
    "# Studio Mac runtime configuration - managed by Settings; contains no secrets."
)

#: The name of the pointer that used to say where the env file lives. It
#: is not read any more; one that is left over is said once and ignored.
CONFIG_LOCATION_NAME = "config-location"

#: The name of the runtime env file, inside the data root.
DEFAULT_ENV_FILE_NAME = "connectors.env"

#: The smallest disk floor the operator may set: 2 GiB.
MIN_DISK_FLOOR_BYTES = 2 * 1024 * 1024 * 1024

#: The queue bounds the operator may set.
MIN_QUEUE_LIMIT = 1
MAX_QUEUE_LIMIT = 30

#: The service fields the operator may change.
EDITABLE_SERVICE_FIELDS = ("enabled", "url", "label", "model", "timeout_s")

#: Which fields of which service the operator may change. The on-device
#: upscaler is always on. The picture service may be turned off: an
#: operator who wants the cloud only says so once and keeps it.
EDITABLE_SERVICE_FIELDS_BY_SERVICE: dict[str, tuple[str, ...]] = {
    "local_comfy": ("url", "enabled"),
    # Provider and model are curated choices in Everyday > Describe.
    "minimax_describe": ("enabled", "timeout_s"),
    "minimax_image": ("enabled", "url", "model", "timeout_s"),
    "gemini_image": ("enabled", "url", "model", "timeout_s"),
    "meta_muse": ("enabled", "url", "model", "timeout_s"),
    "seedance": ("enabled", "url", "model", "timeout_s"),
    "xai_grok": ("enabled", "url", "model", "timeout_s"),
    # Venice is described by data: it has one switch and no address of
    # its own to change.
    "venice": ("enabled",),
    # OpenAI is described by data as well: one switch, one key.
    "openai": ("enabled",),
}


@dataclass(frozen=True, slots=True)
class EnvField:
    """One name the runtime env file may carry, and how it is read.

    ``service`` and ``field`` say which service card the name belongs to;
    ``validator`` says which address rule it obeys.
    """

    name: str
    kind: Literal["flag", "text", "url", "int", "path", "header"]
    default: str
    service: str | None = None
    field: str | None = None
    validator: str = "http"
    minimum: int | None = None
    maximum: int | None = None


#: Every name the runtime env file may carry. Nothing else is ever read.
RUNTIME_FIELDS: tuple[EnvField, ...] = (
    EnvField("STUDIO_MAC_COMFY_ENABLED", "flag", "1",
             service="local_comfy", field="enabled"),
    # The picture model this Mac runs: an id from model_profiles.PROFILES.
    EnvField("STUDIO_MAC_MODEL_PROFILE", "text", "qwen-turbo-8"),
    EnvField("STUDIO_MAC_COMFY_URL", "url", DEFAULT_COMFY_URL,
             service="local_comfy", field="url", validator="comfy"),
    # The header the token of the picture service is sent in. It is a
    # name, never a secret: the token itself lives in the keychain.
    EnvField("STUDIO_MAC_COMFY_AUTH_HEADER", "header",
             DEFAULT_COMFY_AUTH_HEADER),
    EnvField("STUDIO_MAC_COMFY_OUTPUT_ROOT", "path", str(DEFAULT_COMFY_OUTPUT_ROOT)),
    EnvField("STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT", "path",
             str(DEFAULT_COMFY_OWNED_OUTPUT_ROOT)),
    # The models folder of ComfyUI: where the operator's own LoRAs are
    # kept, under the loras subfolder.
    EnvField("STUDIO_MAC_COMFY_MODELS_ROOT", "path", str(DEFAULT_COMFY_MODELS_ROOT)),
    EnvField("STUDIO_MAC_MINIMAX_DESCRIBE_ENABLED", "flag", "1",
             service="minimax_describe", field="enabled"),
    # Kept readable so an existing runtime file remains valid. Provider and
    # model now come from the curated Describe preference, so these legacy
    # values are not exposed as service fields and are not used for calls.
    EnvField("STUDIO_MAC_MINIMAX_DESCRIBE_URL", "url",
             "https://api.minimax.io/anthropic/v1/messages"),
    EnvField("STUDIO_MAC_MINIMAX_DESCRIBE_MODEL", "text", "MiniMax-M3"),
    EnvField("STUDIO_MAC_MINIMAX_DESCRIBE_TIMEOUT_S", "int", "1800",
             service="minimax_describe", field="timeout_s",
             minimum=5, maximum=7200),
    EnvField("STUDIO_MAC_MINIMAX_IMAGE_ENABLED", "flag", "0",
             service="minimax_image", field="enabled"),
    EnvField("STUDIO_MAC_MINIMAX_IMAGE_URL", "url",
             "https://api.minimax.io/v1/image_generation",
             service="minimax_image", field="url"),
    EnvField("STUDIO_MAC_MINIMAX_IMAGE_MODEL", "text", "image-01",
             service="minimax_image", field="model"),
    EnvField("STUDIO_MAC_MINIMAX_IMAGE_TIMEOUT_S", "int", "1800",
             service="minimax_image", field="timeout_s",
             minimum=5, maximum=7200),
    EnvField("STUDIO_MAC_GEMINI_IMAGE_ENABLED", "flag", "0",
             service="gemini_image", field="enabled"),
    EnvField("STUDIO_MAC_GEMINI_IMAGE_URL", "url",
             "https://generativelanguage.googleapis.com/v1beta/models/"
             "gemini-2.5-flash-image:generateContent",
             service="gemini_image", field="url"),
    EnvField("STUDIO_MAC_GEMINI_IMAGE_MODEL", "text", "gemini-2.5-flash-image",
             service="gemini_image", field="model"),
    EnvField("STUDIO_MAC_GEMINI_IMAGE_TIMEOUT_S", "int", "1800",
             service="gemini_image", field="timeout_s",
             minimum=5, maximum=7200),
    EnvField("STUDIO_MAC_META_MUSE_ENABLED", "flag", "0",
             service="meta_muse", field="enabled"),
    EnvField("STUDIO_MAC_META_MUSE_URL", "url", "https://api.meta.ai/v1",
             service="meta_muse", field="url"),
    EnvField("STUDIO_MAC_META_MUSE_MODEL", "text", "muse-image-1.0",
             service="meta_muse", field="model"),
    EnvField("STUDIO_MAC_META_MUSE_TIMEOUT_S", "int", "1800",
             service="meta_muse", field="timeout_s",
             minimum=5, maximum=7200),
    EnvField("STUDIO_MAC_SEEDANCE_ENABLED", "flag", "0",
             service="seedance", field="enabled"),
    EnvField("STUDIO_MAC_SEEDANCE_URL", "url", "https://api.seedance.ai/v1/videos",
             service="seedance", field="url"),
    EnvField("STUDIO_MAC_SEEDANCE_MODEL", "text", "seedance-1.0-pro",
             service="seedance", field="model"),
    EnvField("STUDIO_MAC_SEEDANCE_TIMEOUT_S", "int", "1800",
             service="seedance", field="timeout_s",
             minimum=5, maximum=7200),
    EnvField("STUDIO_MAC_XAI_GROK_ENABLED", "flag", "0",
             service="xai_grok", field="enabled"),
    EnvField("STUDIO_MAC_XAI_GROK_URL", "url", "https://api.x.ai/v1",
             service="xai_grok", field="url"),
    EnvField("STUDIO_MAC_XAI_GROK_MODEL", "text", "grok-imagine-image-2.0",
             service="xai_grok", field="model"),
    EnvField("STUDIO_MAC_XAI_GROK_TIMEOUT_S", "int", "1800",
             service="xai_grok", field="timeout_s",
             minimum=5, maximum=7200),
    # Venice is a provider that is described by data: it is off until
    # the operator says otherwise.
    EnvField("STUDIO_MAC_VENICE_ENABLED", "flag", "0",
             service="venice", field="enabled"),
    # OpenAI is a provider that is described by data too: it makes
    # pictures from words and edits pictures, and it is off until the
    # operator says otherwise.
    EnvField("STUDIO_MAC_OPENAI_ENABLED", "flag", "0",
             service="openai", field="enabled"),
    EnvField("STUDIO_MAC_DISK_FLOOR_GB", "int", "8", minimum=2, maximum=4096),
    EnvField("STUDIO_MAC_QUEUE_LIMIT", "int", "12",
             minimum=MIN_QUEUE_LIMIT, maximum=MAX_QUEUE_LIMIT),
    EnvField("STUDIO_MAC_IMPORT_ALLOW_HOSTS", "text", ""),
)

#: The names, in one map.
RUNTIME_FIELD_BY_NAME: dict[str, EnvField] = {
    field.name: field for field in RUNTIME_FIELDS
}

#: The names a service card owns.
RUNTIME_FIELDS_BY_SERVICE: dict[str, dict[str, EnvField]] = {}
for _field in RUNTIME_FIELDS:
    if _field.service and _field.field:
        RUNTIME_FIELDS_BY_SERVICE.setdefault(_field.service, {})[_field.field] = _field


def _text(env: Mapping[str, str], name: str, default: str) -> str:
    raw = env.get(name)
    if raw is None:
        return default
    raw = raw.strip()
    return raw or default


def _flag(env: Mapping[str, str], name: str, default: bool = False) -> bool:
    raw = env.get(name)
    if raw is None:
        return default
    raw = raw.strip().lower()
    if not raw:
        return default
    return raw in _TRUE_WORDS


def _secret(env: Mapping[str, str], name: str) -> SecretStr | None:
    raw = env.get(name)
    if raw is None:
        return None
    raw = raw.strip()
    if not raw:
        return None
    return SecretStr(raw)


def _port(env: Mapping[str, str], name: str, default: int) -> int:
    raw = _text(env, name, str(default))
    try:
        value = int(raw)
    except ValueError as exc:
        raise StudioMacError(
            "invalid_request",
            "The port must be a number.",
            status=400,
            field=name,
        ) from exc
    if not 1 <= value <= 65535:
        raise StudioMacError(
            "invalid_request",
            "The port is out of range.",
            status=400,
            field=name,
        )
    return value


def _is_loopback_host(host: str) -> bool:
    """Whether a host means this Mac itself."""

    return str(host or "").strip().lower() in LOOPBACK_HOSTS


def _is_private_address(address: Any) -> bool:
    """Whether an address is one the operator's own machines may hold.

    That is the loopback, the CGNAT block Tailscale hands out, the
    private IPv4 blocks of a home network and the unique local IPv6
    addresses. A public address is not one of them.
    """

    if address.is_loopback:
        return True
    if address.version == 4:
        if address in TAILNET_IPV4_NETWORK:
            return True
        return any(address in network for network in LAN_IPV4_NETWORKS)
    return address in ULA_IPV6_NETWORK


def _is_private_name(host: str) -> bool:
    """Whether a name is one of the operator's own network.

    A ``.local`` name and a name with no dot in it are the two ways a
    home network says "the machine next to me". Every other name may
    point anywhere in the world.
    """

    name = str(host or "").strip().lower()
    if not name:
        return False
    return name.endswith(".local") or "." not in name


def _default_resolver(host: str) -> list[str]:
    """The addresses a name answers with.

    An empty answer means the name does not answer at all: the machine
    may simply be off.
    """

    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except (OSError, UnicodeError):
        return []
    found: list[str] = []
    for info in infos:
        try:
            address = str(info[4][0])
        except (IndexError, TypeError):
            continue
        if address and address not in found:
            found.append(address)
    return found


def validate_comfy_url(
    value: str,
    *,
    allow_public: bool = False,
    resolver: Callable[[str], Sequence[str]] | None = None,
) -> str:
    """Accept only an address the picture service may be reached at.

    The picture service may be on this Mac, on the operator's own
    network (a LAN address, a Tailscale address, a private name) or -
    only when the operator says so in the environment - on a public
    host, and then only with https. A public address is refused by
    default. Credentials and fragments are refused always.
    """

    text = str(value or "").strip()
    if not text:
        raise StudioMacError(
            "invalid_request", "A picture service address is required.", status=400
        )
    try:
        parts = urlsplit(text)
        parts.port
    except ValueError as exc:
        raise StudioMacError(
            "invalid_request", "That service address is not valid.", status=400
        ) from exc
    if parts.scheme not in {"http", "https"}:
        raise StudioMacError(
            "invalid_request", "Only http and https addresses are allowed.", status=400
        )
    if parts.username or parts.password:
        raise StudioMacError(
            "invalid_request",
            "Credentials are not allowed in a service address.",
            status=400,
        )
    if parts.fragment:
        raise StudioMacError(
            "invalid_request",
            "That address may not carry a #.",
            status=400,
        )
    host = (parts.hostname or "").lower()
    if not host:
        raise StudioMacError(
            "invalid_request", "That service address is not valid.", status=400
        )
    if _is_loopback_host(host):
        return text.rstrip("/")
    if host.endswith(".ts.net"):
        # A tailnet name is answered through the tailnet only: it must
        # carry https.
        if parts.scheme != "https":
            raise StudioMacError(
                "invalid_request",
                "A tailnet name must be addressed with https.",
                status=400,
            )
        return text.rstrip("/")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        if _is_private_address(address):
            return text.rstrip("/")
        return _public_url(text, parts, allow_public)
    if _is_private_name(host):
        answers = list((resolver or _default_resolver)(host))
        if not answers:
            raise StudioMacError(
                "invalid_request",
                "That name does not answer on this network.",
                status=400,
            )
        for answer in answers:
            try:
                found = ipaddress.ip_address(str(answer))
            except ValueError:
                raise StudioMacError(
                    "invalid_request",
                    "That name does not answer on this network.",
                    status=400,
                ) from None
            if not _is_private_address(found):
                raise StudioMacError(
                    "invalid_request",
                    "That name answers outside your own network.",
                    status=400,
                )
        return text.rstrip("/")
    return _public_url(text, parts, allow_public)


def _public_url(text: str, parts, allow_public: bool) -> str:
    """A public address: only with the operator's say-so, and only https."""

    if not allow_public:
        raise StudioMacError(
            "invalid_request",
            "That address is not on your own network. A public picture service "
            "is only used when STUDIO_MAC_COMFY_ALLOW_PUBLIC=1.",
            status=400,
        )
    if parts.scheme != "https":
        raise StudioMacError(
            "invalid_request",
            "A public picture service must be addressed with https.",
            status=400,
        )
    return text.rstrip("/")


def pin_private_url(url: str, *, resolver=None) -> tuple[str, str, str | None]:
    """Pin a named private URL to one approved address for one request.

    IP literals and loopback names retain their original URL.  Other names
    are resolved once; every answer must be private, and the first approved
    address is used for the connection while the caller preserves Host/SNI.
    """

    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if _is_loopback_host(host):
        return url, parts.netloc, None
    try:
        ipaddress.ip_address(host)
        return url, parts.netloc, None
    except ValueError:
        pass
    answers = list((resolver or _default_resolver)(host))
    if not answers:
        raise StudioMacError("invalid_request", "That name does not answer on this network.", status=400)
    approved = []
    for answer in answers:
        try:
            address = ipaddress.ip_address(str(answer))
        except ValueError:
            raise StudioMacError("invalid_request", "That name does not answer on this network.", status=400) from None
        if not _is_private_address(address):
            raise StudioMacError("invalid_request", "That name answers outside your own network.", status=400)
        approved.append(address)
    pinned_host = f"[{approved[0]}]" if approved[0].version == 6 else str(approved[0])
    port = f":{parts.port}" if parts.port is not None else ""
    pinned = parts._replace(netloc=f"{pinned_host}{port}").geturl()
    return pinned, parts.netloc, host if parts.scheme == "https" else None


def comfy_allow_public(env: Mapping[str, str] | None = None) -> bool:
    """Whether a public picture service is allowed.

    The switch is in the environment only: it is never a setting of the
    screen, and it never reaches the runtime file.
    """

    source = os.environ if env is None else env
    return _flag(source, COMFY_ALLOW_PUBLIC_ENV)


# --------------------------------------------------------------------------
# the runtime env file: values, writing, and where it may live
# --------------------------------------------------------------------------


def _runtime_url(field: EnvField, text: str) -> str:
    """One service address, checked against the rule of its own field."""

    if field.validator == "comfy":
        return validate_comfy_url(text, allow_public=comfy_allow_public())
    try:
        parts = urlsplit(text)
        parts.port
    except ValueError as exc:
        raise StudioMacError(
            "invalid_request",
            "That service address is not valid.",
            status=400,
            field=field.name,
        ) from exc
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise StudioMacError(
            "invalid_request",
            "That service address is not valid.",
            status=400,
            field=field.name,
        )
    if parts.username or parts.password:
        raise StudioMacError(
            "invalid_request",
            "Credentials are not allowed in a service address.",
            status=400,
            field=field.name,
        )
    return text.rstrip("/")


def validate_env_value(field: EnvField, raw: str) -> str:
    """One value, checked and put in its canonical form."""

    text = str(raw if raw is not None else "").strip()
    if "\x00" in text or "\r" in text or "\n" in text:
        raise StudioMacError(
            "invalid_request",
            "That value may not carry a line break.",
            status=400,
            field=field.name,
        )
    if field.kind == "flag":
        lowered = text.lower()
        if lowered in _TRUE_WORDS:
            return "1"
        if lowered in {"0", "false", "no", "off"}:
            return "0"
        raise StudioMacError(
            "invalid_request",
            "That switch is either on or off.",
            status=400,
            field=field.name,
        )
    if field.kind == "int":
        try:
            value = int(text)
        except ValueError as exc:
            raise StudioMacError(
                "invalid_request",
                "That number is not a number.",
                status=400,
                field=field.name,
            ) from exc
        if field.minimum is not None and value < field.minimum:
            raise StudioMacError(
                "invalid_request",
                "That number is below the smallest one this Mac allows.",
                status=400,
                field=field.name,
            )
        if field.maximum is not None and value > field.maximum:
            raise StudioMacError(
                "invalid_request",
                "That number is above the largest one this Mac allows.",
                status=400,
                field=field.name,
            )
        return str(value)
    if field.kind == "url":
        if not text:
            return ""
        return _runtime_url(field, text)
    if field.kind == "header":
        if not HEADER_NAME_PATTERN.match(text):
            raise StudioMacError(
                "invalid_request",
                "That is not a header name.",
                status=400,
                field=field.name,
            )
        return text
    if field.kind == "path":
        return str(Path(text).expanduser())
    if field.kind == "text" and not text:
        return field.default
    return text


def runtime_defaults() -> dict[str, str]:
    """Every name the runtime env file may carry, at its shipped value."""

    return {field.name: field.default for field in RUNTIME_FIELDS}


def runtime_from_env(
    env: Mapping[str, str], *, strict: bool = False
) -> dict[str, str]:
    """The runtime values the environment carries, over the shipped ones.

    A wrong value is refused when ``strict`` is set. Otherwise it is passed
    over: a wrong address must never stop this Mac from starting.
    """

    values = runtime_defaults()
    for field in RUNTIME_FIELDS:
        raw = env.get(field.name)
        if raw is None:
            continue
        try:
            values[field.name] = validate_env_value(field, raw)
        except StudioMacError:
            if strict:
                raise
    return values


def render_env_file(values: Mapping[str, str]) -> str:
    """The env file as text: a header, then the names in order.

    Only the names the schema knows are written, and only their values:
    no comment, no blank line and no secret ever reaches the file.
    """

    lines = [RUNTIME_ENV_HEADER]
    for name in sorted(values):
        field = RUNTIME_FIELD_BY_NAME.get(name)
        if field is None:
            continue
        value = str(values[name] or "")
        if "\x00" in value or "\r" in value or "\n" in value:
            raise StudioMacError(
                "invalid_request",
                "That value may not carry a line break.",
                status=400,
                field=name,
            )
        lines.append(f"{name}={value}")
    return "\n".join(lines) + "\n"


def parse_env_file(text: str) -> dict[str, str]:
    """The values of an env file, read as data.

    The file is never sourced as shell: every line is split at its first
    ``=`` and the name must be one this Mac knows.
    """

    # The same rules as the start script's `IFS='=' read -r name value`:
    # the name is everything before the first "=" exactly as written (so
    # "NAME = value" is not a name the Mac knows and is skipped), the value
    # is the rest as written, and a later line wins over an earlier one.
    found: dict[str, str] = {}
    for line in str(text or "").splitlines():
        if not line or line.startswith("#"):
            continue
        name, separator, value = line.partition("=")
        if not separator or name not in RUNTIME_FIELD_BY_NAME:
            continue
        found[name] = value
    return found


def _fsync_dir(directory: Path) -> None:
    """Tell the disk that a name in this folder changed."""

    try:
        handle = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(handle)
    except OSError:
        pass
    finally:
        os.close(handle)


def atomic_write(path: Path, text: str, *, mode: int = 0o600) -> None:
    """Write a file without ever leaving a half-written one behind.

    The new text goes to a file of its own in the same folder, it is
    flushed to the disk, and only then does it take the place of the old
    one. A failure leaves the old file exactly as it was.
    """

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.parent / f".{target.name}.{secrets.token_hex(6)}.tmp"
    handle = os.open(str(temporary), os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(str(temporary), mode)
        os.replace(str(temporary), str(target))
        os.chmod(str(target), mode)
        _fsync_dir(target.parent)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def runtime_env_path(data_root: Path) -> Path:
    """Where the runtime env file lives: in the data root, always.

    The file is read as data, and it is the one file the operator may
    edit by hand. It is in the data root of this Mac, and nowhere else.
    """

    return Path(data_root) / DEFAULT_ENV_FILE_NAME


def stale_pointer(data_root: Path) -> Path:
    """The pointer that used to say where the env file lives.

    The pointer is not read any more. One that is left over is said
    once, at the start of this Mac, and then ignored.
    """

    return Path(data_root) / "runtime" / CONFIG_LOCATION_NAME


def read_runtime_values(path: Path) -> dict[str, str]:
    """The values of the runtime env file, over the shipped ones."""

    values = runtime_defaults()
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return values
    for name, raw in parse_env_file(text).items():
        field = RUNTIME_FIELD_BY_NAME.get(name)
        if field is None:
            continue
        try:
            values[name] = validate_env_value(field, raw)
        except StudioMacError:
            continue
    return values


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable settings, derived from the environment."""

    data_root: Path
    db_path: Path
    artifacts_root: Path
    assets_root: Path
    videos_root: Path
    models_root: Path
    logs_root: Path
    runtime_root: Path
    custom_providers_root: Path
    error_log: Path

    host: Literal["127.0.0.1"]
    port: int
    comfy_base_url: str
    comfy_output_root: Path
    comfy_owned_output_root: Path
    #: The models folder of ComfyUI. The operator's own LoRAs are kept
    #: here, under the loras subfolder, so that ComfyUI reads them like
    #: any other LoRA.
    comfy_models_root: Path
    render_min_free_bytes: int

    #: Whether the picture service is somewhere else than this Mac.
    comfy_is_remote: bool = False

    #: Whether a public picture service is allowed. The operator says so
    #: in the environment: it is never a setting of the screen.
    comfy_allow_public: bool = False

    #: The header the token of the picture service is sent in.
    comfy_auth_header: str = DEFAULT_COMFY_AUTH_HEADER

    #: The token of the picture service, when there is one. It comes
    #: from the keychain, it is never written down and never published.
    comfy_auth_token: SecretStr | None = None

    minimax_api_key: SecretStr | None = None
    minimax_image_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    meta_muse_api_key: SecretStr | None = None
    seedance_api_key: SecretStr | None = None
    xai_api_key: SecretStr | None = None

    minimax_image_enabled: bool = False
    gemini_image_enabled: bool = False
    meta_muse_enabled: bool = False
    seedance_enabled: bool = False
    xai_grok_enabled: bool = False
    #: Whether the provider that is described by data is on. It is off
    #: until the operator says otherwise, and it needs a key as well.
    venice_enabled: bool = False
    #: Whether the other provider that is described by data is on: the
    #: one that makes pictures with OpenAI.
    openai_enabled: bool = False

    #: The queue: how many pictures may wait for their turn.
    max_waiting_jobs: int = 12

    #: How long one picture may run before it is given up on. This is an
    #: implementation detail, not a setting of the screen.
    poll_timeout_s: float = POLL_TIMEOUT_S

    #: The shortest wait between two polls of a running job. This is an
    #: implementation detail, not a setting of the screen.
    poll_interval_s: float = 5.0

    #: The hosts a picture import may fetch from.
    import_allow_hosts: str = ""

    #: Whether the picture service on this Mac may run.
    comfy_enabled: bool = True

    #: The picture model this Mac runs (an id from model_profiles.PROFILES).
    model_profile: str = "qwen-turbo-8"

    #: The edition of this Mac: the file that says which services and
    #: which screens it has. Empty when it has none, and then it is the
    #: whole product.
    edition_path: str = ""

    #: The cloud services: their address, their model and their patience.
    minimax_describe_enabled: bool = True
    minimax_describe_url: str = ""
    minimax_describe_model: str = "MiniMax-M3"
    minimax_describe_timeout_s: float = 1800.0
    minimax_image_url: str = ""
    minimax_image_model: str = "image-01"
    minimax_image_timeout_s: float = 1800.0
    gemini_image_url: str = ""
    gemini_image_model: str = "gemini-2.5-flash-image"
    gemini_image_timeout_s: float = 1800.0
    meta_muse_url: str = ""
    meta_muse_model: str = "muse-image-1.0"
    meta_muse_timeout_s: float = 1800.0
    seedance_url: str = ""
    seedance_model: str = "seedance-1.0-pro"
    seedance_timeout_s: float = 1800.0
    xai_grok_url: str = ""
    xai_grok_model: str = "grok-imagine-image-2.0"
    xai_grok_timeout_s: float = 1800.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Settings":
        data_root = Path(
            _text(env, "STUDIO_MAC_DATA_ROOT", str(host.default_data_root()))
        ).expanduser()

        host_address = _text(env, "STUDIO_MAC_HOST", LOOPBACK_HOST)
        if host_address != LOOPBACK_HOST:
            raise StudioMacError(
                "invalid_request",
                "Studio Mac may only listen on 127.0.0.1.",
                status=400,
                field="STUDIO_MAC_HOST",
            )
        port = _port(env, "STUDIO_MAC_PORT", DEFAULT_PORT)

        # The runtime names, as the environment carries them. A wrong value
        # is passed over here: it must not stop this Mac from starting.
        runtime = runtime_from_env(env)

        allow_public = comfy_allow_public(env)
        comfy_base_url = validate_comfy_url(
            _text(env, "STUDIO_MAC_COMFY_URL", DEFAULT_COMFY_URL),
            allow_public=allow_public,
        )
        comfy_output_root = Path(
            _text(env, "STUDIO_MAC_COMFY_OUTPUT_ROOT", str(DEFAULT_COMFY_OUTPUT_ROOT))
        ).expanduser()
        comfy_owned_output_root = Path(
            _text(
                env,
                "STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT",
                str(DEFAULT_COMFY_OWNED_OUTPUT_ROOT),
            )
        ).expanduser()
        comfy_models_root = Path(
            _text(
                env,
                "STUDIO_MAC_COMFY_MODELS_ROOT",
                str(DEFAULT_COMFY_MODELS_ROOT),
            )
        ).expanduser()

        floor_gb = int(runtime["STUDIO_MAC_DISK_FLOOR_GB"])
        return cls(
            data_root=data_root,
            db_path=data_root / "studio-mac.db",
            artifacts_root=data_root / "artifacts",
            assets_root=data_root / "assets",
            videos_root=data_root / "videos",
            models_root=data_root / "models",
            logs_root=data_root / "logs",
            runtime_root=data_root / "runtime",
            custom_providers_root=data_root / "providers",
            error_log=data_root / "logs" / "errors.log",
            host=LOOPBACK_HOST,
            port=port,
            # The edition of this Mac: the file that says which services
            # and which screens it has. It is read once, at the start.
            edition_path=_text(env, "STUDIO_MAC_EDITION", ""),
            comfy_base_url=comfy_base_url,
            comfy_output_root=comfy_output_root,
            comfy_owned_output_root=comfy_owned_output_root,
            comfy_models_root=comfy_models_root,
            comfy_is_remote=not _is_loopback_host(
                urlsplit(comfy_base_url).hostname or ""
            ),
            comfy_allow_public=allow_public,
            comfy_auth_header=runtime["STUDIO_MAC_COMFY_AUTH_HEADER"],
            comfy_auth_token=_secret(env, COMFY_AUTH_TOKEN_ENV),
            render_min_free_bytes=max(
                MIN_DISK_FLOOR_BYTES, floor_gb * 1024 * 1024 * 1024
            ),
            minimax_api_key=_secret(env, "MINIMAX_API_KEY"),
            # One MiniMax key; an old separate picture key still wins.
            minimax_image_api_key=_secret(env, "MINIMAX_IMAGE_API_KEY") or _secret(env, "MINIMAX_API_KEY"),
            gemini_api_key=_secret(env, "GEMINI_API_KEY"),
            meta_muse_api_key=_secret(env, "MODEL_API_KEY"),
            seedance_api_key=_secret(env, "SEEDANCE_API_KEY"),
            xai_api_key=_secret(env, "XAI_API_KEY"),
            minimax_image_enabled=_flag(env, "STUDIO_MAC_MINIMAX_IMAGE_ENABLED"),
            gemini_image_enabled=_flag(env, "STUDIO_MAC_GEMINI_IMAGE_ENABLED"),
            meta_muse_enabled=_flag(env, "STUDIO_MAC_META_MUSE_ENABLED"),
            seedance_enabled=_flag(env, "STUDIO_MAC_SEEDANCE_ENABLED"),
            xai_grok_enabled=_flag(env, "STUDIO_MAC_XAI_GROK_ENABLED"),
            venice_enabled=runtime["STUDIO_MAC_VENICE_ENABLED"] == "1",
            openai_enabled=runtime["STUDIO_MAC_OPENAI_ENABLED"] == "1",
            max_waiting_jobs=int(runtime["STUDIO_MAC_QUEUE_LIMIT"]),
            import_allow_hosts=runtime["STUDIO_MAC_IMPORT_ALLOW_HOSTS"],
            comfy_enabled=runtime["STUDIO_MAC_COMFY_ENABLED"] == "1",
            model_profile=runtime["STUDIO_MAC_MODEL_PROFILE"],
            minimax_describe_enabled=runtime["STUDIO_MAC_MINIMAX_DESCRIBE_ENABLED"] == "1",
            minimax_describe_url=runtime["STUDIO_MAC_MINIMAX_DESCRIBE_URL"],
            minimax_describe_model=runtime["STUDIO_MAC_MINIMAX_DESCRIBE_MODEL"],
            minimax_describe_timeout_s=float(
                runtime["STUDIO_MAC_MINIMAX_DESCRIBE_TIMEOUT_S"]
            ),
            minimax_image_url=runtime["STUDIO_MAC_MINIMAX_IMAGE_URL"],
            minimax_image_model=runtime["STUDIO_MAC_MINIMAX_IMAGE_MODEL"],
            minimax_image_timeout_s=float(runtime["STUDIO_MAC_MINIMAX_IMAGE_TIMEOUT_S"]),
            gemini_image_url=runtime["STUDIO_MAC_GEMINI_IMAGE_URL"],
            gemini_image_model=runtime["STUDIO_MAC_GEMINI_IMAGE_MODEL"],
            gemini_image_timeout_s=float(runtime["STUDIO_MAC_GEMINI_IMAGE_TIMEOUT_S"]),
            meta_muse_url=runtime["STUDIO_MAC_META_MUSE_URL"],
            meta_muse_model=runtime["STUDIO_MAC_META_MUSE_MODEL"],
            meta_muse_timeout_s=float(runtime["STUDIO_MAC_META_MUSE_TIMEOUT_S"]),
            seedance_url=runtime["STUDIO_MAC_SEEDANCE_URL"],
            seedance_model=runtime["STUDIO_MAC_SEEDANCE_MODEL"],
            seedance_timeout_s=float(runtime["STUDIO_MAC_SEEDANCE_TIMEOUT_S"]),
            xai_grok_url=runtime["STUDIO_MAC_XAI_GROK_URL"],
            xai_grok_model=runtime["STUDIO_MAC_XAI_GROK_MODEL"],
            xai_grok_timeout_s=float(runtime["STUDIO_MAC_XAI_GROK_TIMEOUT_S"]),
        )

    def ensure_directories(self) -> None:
        """Create the folders the product writes into."""

        for path in (
            self.data_root,
            self.artifacts_root,
            self.assets_root,
            self.videos_root,
            self.models_root,
            self.logs_root,
            self.runtime_root,
            self.custom_providers_root,
        ):
            path.mkdir(parents=True, exist_ok=True)

    def public_counts_path(self) -> str:
        """A display label for the data root, never the path itself."""

        return DATA_ROOT_LABEL

    @property
    def comfy_host(self) -> str:
        """The host of the picture service, as it is written."""

        return (urlsplit(self.comfy_base_url).hostname or "").lower()

    @property
    def comfy_is_public(self) -> bool:
        """Whether the picture service is somewhere in the world.

        A tailnet name and a private name are not: they answer inside
        the operator's own network.
        """

        host = self.comfy_host
        if not host:
            return False
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            return not _is_private_name(host) and not host.endswith(".ts.net")
        return not _is_private_address(address)

    @property
    def comfy_mode(self) -> str:
        """Where the picture service is: ``local``, ``private`` or ``public``."""

        if not self.comfy_is_remote:
            return "local"
        return "public" if self.comfy_is_public else "private"

    @property
    def comfy_label(self) -> str:
        """The name of the picture service: this Mac, or the other one."""

        if not self.comfy_is_remote:
            return "This Mac"
        return f"Your ComfyUI ({self.comfy_host})"
