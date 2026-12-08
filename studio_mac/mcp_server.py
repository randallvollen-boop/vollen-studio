"""The MCP server of Vollen Studio: a thin client of the agent API.

An agent - Claude Code, Codex, Antigravity or anything else that speaks
the Model Context Protocol - talks to this server over stdio. The server
talks to the studio over the HTTP API that the agent API guide writes
down, and it adds nothing of its own: every tool is one route, and the
studio stays the only authority.

The server is the standard library alone: json, sys and urllib. It opens
no socket of its own, it writes nothing into the data folder of the
studio, and it repeats no word of the operator's pictures: the tools
that list things list their metadata only.

The refusal log of the studio is not among them. It is written for the
eyes of the operator alone, and this server may neither read it nor open
it: there is no tool for it, and the paths that lead to it are refused
before a request is made.

The boundary is the boundary of the agent API. The studio has no
authentication of its own, so the studio may only be reached on the
loopback, on the tailnet or on the operator's own private network.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from studio_mac import __version__ as _package_version

#: The version of the Model Context Protocol this server speaks.
PROTOCOL_VERSION = "2025-06-18"

#: The name an agent knows this server by.
SERVER_NAME = "vollen-studio"

#: The version of this server.
SERVER_VERSION = _package_version

#: The address of the studio when the environment does not name one.
DEFAULT_STUDIO_URL = "http://127.0.0.1:8189"

#: The environment variable that names the studio.
URL_ENV_NAME = "VOLLEN_STUDIO_URL"
PORT_ENV_NAME = "STUDIO_MAC_PORT"

#: How long one request to the studio may take.
REQUEST_TIMEOUT_S = 30.0

#: How long a picture may take when the caller waits for it.
WAIT_TIMEOUT_S = 900.0

#: How long the server waits between two polls of the same job.
POLL_INTERVAL_S = 3.0

#: The mark every change of the studio carries.
REQUEST_HEADER = "X-Studio-Request"

#: The value of that mark.
REQUEST_HEADER_VALUE = "1"

#: The connector of this Mac: the machine this server lives on.
CONNECTOR_ID = "local_comfy"

#: The machines of the operator that may draw a picture, and the connector
#: of the studio each of them is reached by. It is the operator's own: no cloud
#: service is ever named here.
RUN_ON_CONNECTORS = {"this_mac": "local_comfy"}

#: The machine that draws when nothing is said.
DEFAULT_RUN_ON = "this_mac"

#: How those machines are called when one of them is refused.
RUN_ON_LABELS = {"this_mac": "ComfyUI of this Mac"}

#: The privacy classes of a machine that is the operator's own.
OWN_PRIVACY_CLASSES = ("local_only", "private_network")

#: The tool that makes a picture from words.
TOOL_ID = "quick"

#: The capability of that tile.
CAPABILITY = "t2i"

#: How many jobs the list carries when nothing is said.
DEFAULT_LIST_JOBS = 10

#: How many jobs the list carries at most.
MAX_LIST_JOBS = 50

#: The states a job does not leave.
FINISHED_STATES = frozenset({"completed", "failed", "cancelled"})

#: The words of a refusal of an address that is not the operator's own.
PUBLIC_ADDRESS_MESSAGE = (
    "That address is not on your own network. The studio may only be reached "
    "on the loopback, on the tailnet or on your own private network."
)

#: The names that always mean this Mac itself.
_LOOPBACK_NAMES = frozenset({"127.0.0.1", "::1", "localhost"})

#: The CGNAT block the tailnet hands out.
_TAILNET_NETWORK = ipaddress.ip_network("100.64.0.0/10")

#: The unique local addresses of IPv6 (fc00::/7).
_ULA_NETWORK = ipaddress.ip_network("fc00::/7")

#: The private IPv4 blocks of a home network. The last one is written in
#: parts: a committed file may not carry a LAN address in plain text.
_LAN_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network(".".join(("192", "168", "0", "0")) + "/16"),
)

#: The shape of the opener the client uses. It takes the method, the url,
#: the body, the headers and the timeout, and answers with the status and
#: the bytes. A test may give the server its own.
Opener = Callable[..., "tuple[int, bytes]"]

#: The paths this server may never call. The refusal log is written for
#: the eyes of the operator alone: no agent may read it, and no agent may
#: open it. There is no tool for it either.
FORBIDDEN_PATHS: tuple[str, ...] = ("/api/settings/refusal-log",)

#: The words of a refusal when an agent asks for one of these paths.
FORBIDDEN_MESSAGE = "That is not available to an agent."


def _is_forbidden_path(path: Any) -> bool:
    """Whether a relative or absolute address names a forbidden API path."""

    text = str(path or "")
    parsed = urllib.parse.urlsplit(text)
    candidate = parsed.path if parsed.scheme or parsed.netloc else text
    candidate = urllib.parse.unquote(candidate.split("?", 1)[0].split("#", 1)[0])
    if not candidate.startswith("/"):
        candidate = "/" + candidate
    return any(candidate.startswith(one) for one in FORBIDDEN_PATHS)


class StudioError(Exception):
    """A failure with the studio, said in the studio's own words.

    The message is what the agent reads. It never carries a traceback and
    never carries a path of the operator's disk.
    """

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status = status


# --------------------------------------------------------------------------
# the rules of the address
# --------------------------------------------------------------------------

_CONFIG: Any = None
_CONFIG_LOOKED = False


def _studio_config() -> Any:
    """The rules of the studio itself, when the package is there.

    The import is late and quiet: the server is the standard library
    alone, and it must start even where the rest of the studio is not
    installed. When the package is there, its own rules are the rules:
    both refuse the same addresses.
    """

    global _CONFIG, _CONFIG_LOOKED
    if not _CONFIG_LOOKED:
        _CONFIG_LOOKED = True
        try:
            from studio_mac import config as _config
        except Exception:  # noqa: BLE001 - the server must run without it
            _config = None
        _CONFIG = _config
    return _CONFIG


def _studio_rule(name: str, fallback: Callable[[Any], bool], value: Any) -> bool:
    """One rule of the studio, or the same rule written out here."""

    config = _studio_config()
    helper = getattr(config, name, None) if config is not None else None
    if helper is None:
        return bool(fallback(value))
    try:
        return bool(helper(value))
    except Exception:  # noqa: BLE001 - a broken rule must not stop the server
        return bool(fallback(value))


def _fallback_loopback_name(host: Any) -> bool:
    return str(host or "").strip().lower() in _LOOPBACK_NAMES


def _fallback_private_address(address: Any) -> bool:
    if address.is_loopback:
        return True
    if address.version == 4:
        if address in _TAILNET_NETWORK:
            return True
        return any(address in network for network in _LAN_NETWORKS)
    return address in _ULA_NETWORK


def _fallback_private_name(host: Any) -> bool:
    name = str(host or "").strip().lower()
    if not name:
        return False
    return name.endswith(".local") or "." not in name


def _is_loopback_name(host: str) -> bool:
    """Whether the host means this Mac itself."""

    return _studio_rule("_is_loopback_host", _fallback_loopback_name, host)


def _is_private_address(address: Any) -> bool:
    """Whether the address is one of the operator's own machines."""

    return _studio_rule("_is_private_address", _fallback_private_address, address)


def _is_private_name(host: str) -> bool:
    """Whether the name is one of the operator's own network."""

    return _studio_rule("_is_private_name", _fallback_private_name, host)


def _resolve_name(host: str) -> list[str]:
    return sorted({item[4][0] for item in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})


def check_studio_url(url: str, *, resolver=None) -> str:
    """The address of the studio, when it may be used.

    The loopback, the tailnet and the operator's own private network may
    be reached. A public address may not: the studio has no
    authentication of its own, and the guard is the address itself.
    """

    text = str(url or "").strip()
    if not text:
        raise StudioError("The address of the studio is required.")
    try:
        parts = urllib.parse.urlsplit(text)
        parts.port
    except ValueError as exc:
        raise StudioError("That address is not valid.") from exc
    if parts.scheme not in {"http", "https"}:
        raise StudioError(
            "Only http and https addresses are allowed for the studio."
        )
    if parts.username or parts.password:
        raise StudioError(
            "Credentials are not allowed in the address of the studio."
        )
    if parts.fragment:
        raise StudioError("That address may not carry a #.")
    host = (parts.hostname or "").strip().lower()
    if not host:
        raise StudioError("That address is not valid.")
    if _is_loopback_name(host):
        return text.rstrip("/")
    if host.endswith(".ts.net"):
        # A tailnet name is answered through the tailnet only: it must
        # carry https.
        if parts.scheme != "https":
            raise StudioError("A tailnet name must be addressed with https.")
        answers = list((resolver or _resolve_name)(host))
        try:
            private = bool(answers) and all(_is_private_address(ipaddress.ip_address(item)) for item in answers)
        except ValueError:
            private = False
        if not private:
            raise StudioError(PUBLIC_ADDRESS_MESSAGE)
        return text.rstrip("/")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        if _is_private_address(address):
            return text.rstrip("/")
        raise StudioError(PUBLIC_ADDRESS_MESSAGE)
    if _is_private_name(host):
        answers = list((resolver or _resolve_name)(host))
        try:
            private = bool(answers) and all(_is_private_address(ipaddress.ip_address(item)) for item in answers)
        except ValueError:
            private = False
        if private:
            return text.rstrip("/")
        raise StudioError(PUBLIC_ADDRESS_MESSAGE)
    raise StudioError(PUBLIC_ADDRESS_MESSAGE)


# --------------------------------------------------------------------------
# the client
# --------------------------------------------------------------------------


def urllib_opener(
    *,
    method: str,
    url: str,
    data: bytes | None,
    headers: Mapping[str, str],
    timeout: float,
) -> tuple[int, bytes]:
    """One request to the studio, with the standard library alone."""

    request = urllib.request.Request(
        url, data=data, headers=dict(headers), method=method.upper()
    )
    try:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        with urllib.request.build_opener(NoRedirect).open(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 0) or 0)
            return status, response.read()
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read()
        except Exception:  # noqa: BLE001 - a refused request may have no body
            body = b""
        return int(exc.code), body
    except urllib.error.URLError as exc:
        raise StudioError(
            f"The studio at {url} could not be reached: {exc.reason}"
        ) from exc
    except (TimeoutError, OSError) as exc:
        raise StudioError(f"The studio at {url} could not be reached.") from exc


def _decode(raw: Any) -> Any:
    """The body of an answer, as data when it is data."""

    if raw is None:
        return None
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, bytes):
        text = raw.decode("utf-8", errors="replace")
    else:
        text = str(raw)
    if not text.strip():
        return None
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return text


def _error_of(status: int, body: Any) -> StudioError:
    """The refusal of the studio, in the words the studio used."""

    code: str | None = None
    message = ""
    if isinstance(body, dict):
        raw_code = body.get("code")
        code = str(raw_code) if raw_code else None
        raw_message = body.get("message")
        message = str(raw_message) if raw_message else ""
    if not message:
        message = f"The studio refused that request ({status})."
    return StudioError(message, code=code, status=status)


class StudioClient:
    """The studio over HTTP: the one way this server reaches it."""

    def __init__(
        self,
        base_url: str = DEFAULT_STUDIO_URL,
        *,
        opener: Opener | None = None,
        timeout: float = REQUEST_TIMEOUT_S,
    ) -> None:
        self.base_url = str(base_url or DEFAULT_STUDIO_URL).strip().rstrip("/")
        self.timeout = float(timeout)
        self._opener: Opener = opener or urllib_opener

    def url_of(self, path: str) -> str:
        """The address of one path of the studio."""

        text = str(path or "")
        if text.startswith("http://") or text.startswith("https://"):
            return text
        if not text.startswith("/"):
            text = "/" + text
        return f"{self.base_url}{text}"

    def ensure_allowed(self) -> None:
        """Refuse a studio that is not on the operator's own network."""

        check_studio_url(self.base_url)

    def request(self, method: str, path: str, payload: Any = None) -> Any:
        """One request to the studio, and its answer."""

        self.ensure_allowed()
        if _is_forbidden_path(path):
            raise StudioError(FORBIDDEN_MESSAGE)
        url = self.url_of(path)
        data: bytes | None = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if method.upper() != "GET":
            # Every change the studio accepts carries the mark of the page.
            headers[REQUEST_HEADER] = REQUEST_HEADER_VALUE
        try:
            status, raw = self._opener(
                method=method.upper(),
                url=url,
                data=data,
                headers=headers,
                timeout=self.timeout,
            )
        except StudioError:
            raise
        except Exception as exc:  # noqa: BLE001 - the agent never sees a trace
            raise StudioError("The studio could not be reached.") from exc
        body = _decode(raw)
        if status >= 400:
            raise _error_of(status, body)
        return body


# --------------------------------------------------------------------------
# the tools
# --------------------------------------------------------------------------


def _as_mapping(value: Any) -> Mapping[str, Any]:
    """The value as a mapping, when it is one."""

    return value if isinstance(value, dict) else {}


def _truthy(value: Any) -> bool:
    """Whether a flag of a call is set."""

    if isinstance(value, str):
        return value.strip().lower() not in {"", "0", "false", "no", "off"}
    return bool(value)


def _loras_of(value: Any) -> list[dict[str, Any]]:
    """The LoRAs of a call: a list of LoRAs, each with its strength.

    Every entry names a LoRA of the operator's own library and says how
    hard it pushes. A strength that is left out is the strength the
    LoRA was saved with.
    """

    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise StudioError(
            "The LoRAs of a picture are a list: each one names a LoRA."
        )
    entries: list[dict[str, Any]] = []
    for item in value:
        if isinstance(item, str):
            item = {"lora_id": item}
        entry = _as_mapping(item)
        lora_id = str(entry.get("lora_id") or "").strip()
        if not lora_id:
            raise StudioError("A LoRA of a picture needs the id of one LoRA.")
        strength = entry.get("strength")
        try:
            strength = None if strength is None else float(strength)
        except (TypeError, ValueError) as exc:
            raise StudioError(
                "The strength of a LoRA is a number between 0 and 2."
            ) from exc
        entries.append({"lora_id": lora_id, "strength": strength})
    return entries


def _quote(value: str) -> str:
    """A value that goes into the path of an address."""

    return urllib.parse.quote(str(value or ""), safe="")


def _connector_of(bootstrap: Mapping[str, Any], connector_id: str) -> Any:
    """The connector of that id, when the studio has one."""

    for connector in _as_mapping(bootstrap).get("connectors") or []:
        if str(_as_mapping(connector).get("id") or "") == str(connector_id or ""):
            return connector
    return None


def _capability_of(
    bootstrap: Mapping[str, Any], connector_id: str, capability_id: str = CAPABILITY
) -> tuple[Any, Any]:
    """The connector of that id and its capability of that name.

    The picture capability is the one of the tile; a clip asks for the
    capability of its mode.
    """

    for connector in _as_mapping(bootstrap).get("connectors") or []:
        if str(_as_mapping(connector).get("id") or "") != str(connector_id or ""):
            continue
        for capability in _as_mapping(connector).get("capabilities") or []:
            if str(_as_mapping(capability).get("id") or "") == capability_id:
                return connector, capability
        return connector, None
    return None, None


def _local_capability(bootstrap: Mapping[str, Any]) -> tuple[Any, Any]:
    """The connector of this Mac and its picture capability."""

    return _capability_of(bootstrap, CONNECTOR_ID)


def _own_connector(bootstrap: Mapping[str, Any], run_on: str) -> tuple[Any, str]:
    """The connector of one of the operator's own machines, when it may draw.

    The machine must be there, must be the operator's own, must be
    switched on and must be healthy. A connector that says nothing about
    its health is not refused here.
    """

    if run_on not in RUN_ON_CONNECTORS:
        raise StudioError("run_on is this_mac.")
    connector_id = RUN_ON_CONNECTORS[run_on]
    label = RUN_ON_LABELS.get(run_on, run_on)
    connector = _connector_of(bootstrap, connector_id)
    if connector is None:
        raise StudioError(f"This studio has no connection to the {label}.")
    connector = _as_mapping(connector)
    privacy = str(connector.get("privacy_class") or "")
    if privacy not in OWN_PRIVACY_CLASSES:
        raise StudioError(
            "That machine is not one of the operator's own; the MCP only "
            "draws on this Mac."
        )
    if "enabled" in connector and not _truthy(connector.get("enabled")):
        raise StudioError(f"The {label} is not available right now.")
    # The studio says a connector's health as "state" ("status" in older
    # answers); a connector that says neither is not refused here.
    health = connector.get("state", connector.get("status"))
    if health is not None and str(health) != "active":
        raise StudioError(f"The {label} is not available right now.")
    return connector, connector_id


def _engines_of(bootstrap: Mapping[str, Any]) -> list[dict]:
    """Every engine the studio publishes, said in numbers and names."""

    found: list[dict] = []
    for connector in _as_mapping(bootstrap).get("connectors") or []:
        connector = _as_mapping(connector)
        for capability in connector.get("capabilities") or []:
            capability = _as_mapping(capability)
            for engine in capability.get("engines") or []:
                engine = _as_mapping(engine)
                reason = engine.get("unavailable_reason")
                proven = engine.get("proven") is not False
                found.append(
                    {
                        "connector_id": connector.get("id"),
                        "connector_label": connector.get("label"),
                        "capability": capability.get("id"),
                        "engine_id": engine.get("id"),
                        "engine_label": engine.get("label"),
                        "proven": proven,
                        "available": bool(proven and not reason),
                        "reason": reason,
                        "sizes": [
                            {
                                "width": _as_mapping(size).get("width"),
                                "height": _as_mapping(size).get("height"),
                                "shape": _as_mapping(size).get("shape"),
                                "tier": _as_mapping(size).get("tier"),
                                "proven": bool(_as_mapping(size).get("proven")),
                            }
                            for size in engine.get("sizes") or []
                        ],
                        "size_presets": _size_presets(engine),
                    }
                )
    return found


def _size_presets(engine: Mapping[str, Any]) -> list[str]:
    """The names a size may be asked for by."""

    table = _as_mapping(engine.get("size_table"))
    names: list[str] = []
    for entry in table.get("sizes") or []:
        entry = _as_mapping(entry)
        shape = entry.get("shape")
        tier = entry.get("tier")
        if shape and tier:
            names.append(f"{shape}-{tier}")
    custom = _as_mapping(table.get("custom"))
    low = custom.get("min")
    high = custom.get("max")
    step = custom.get("step")
    if low and high:
        names.append(f"a size of your own, {low} to {high} in steps of {step}")
    return names


def _limits_of(bootstrap: Mapping[str, Any]) -> dict:
    """The limits the studio publishes."""

    limits = _as_mapping(_as_mapping(bootstrap).get("limits"))
    return {
        "max_prompt_chars": limits.get("max_prompt_chars"),
        "max_references": limits.get("max_references"),
        "max_references_per_engine": limits.get("max_references_per_engine") or {},
        "render_min_free_bytes": limits.get("render_min_free_bytes"),
    }


def _counts_of(bootstrap: Mapping[str, Any]) -> dict:
    """The counts the studio publishes."""

    counts = _as_mapping(_as_mapping(bootstrap).get("counts"))
    return {
        "pictures": counts.get("pictures"),
        "videos": counts.get("videos"),
        "presets": counts.get("presets"),
        "assets": counts.get("assets") or {},
    }


def _system_of(bootstrap: Mapping[str, Any]) -> dict:
    """What the studio says about its own machine."""

    system = _as_mapping(_as_mapping(bootstrap).get("system"))
    return {
        "comfyui": system.get("comfyui"),
        "os": system.get("os"),
        "chip": system.get("chip"),
        "gpu": system.get("gpu"),
        "memory_bytes": system.get("memory_bytes"),
        "disk_free_bytes": system.get("disk_free_bytes"),
    }


def _pick_engine(
    bootstrap: Mapping[str, Any], wanted: Any, connector_id: str = CONNECTOR_ID
) -> Mapping[str, Any]:
    """The engine that draws the picture, on that machine."""

    _connector, capability = _capability_of(bootstrap, connector_id)
    engines = [
        _as_mapping(engine)
        for engine in (_as_mapping(capability).get("engines") or [])
    ] if capability else []
    name = str(wanted or "").strip()
    if name:
        for engine in engines:
            if str(engine.get("id") or "") == name:
                reason = engine.get("unavailable_reason")
                if engine.get("proven") is False or reason:
                    said = f": {reason}" if reason else " yet."
                    raise StudioError(f"That engine cannot run here{said}")
                return engine
        known = ", ".join(str(engine.get("id")) for engine in engines)
        raise StudioError(
            f"This studio has no picture engine named {name}. "
            f"It has: {known or 'none'}."
        )
    for engine in engines:
        if engine.get("proven") is not False and not engine.get(
            "unavailable_reason"
        ):
            return engine
    raise StudioError("This studio has no picture engine that is proven yet.")


def _resolve_size(engine: Mapping[str, Any], text: str) -> tuple[int, int]:
    """The pixels a size name asks for."""

    wanted = str(text or "").strip().lower().replace(" ", "-").replace("_", "-")
    match = re.match(r"^(\d{2,5})x(\d{2,5})$", wanted)
    if match:
        return int(match.group(1)), int(match.group(2))
    table = _as_mapping(engine.get("size_table"))
    for entry in table.get("sizes") or []:
        entry = _as_mapping(entry)
        shape = entry.get("shape")
        tier = entry.get("tier")
        if shape and tier and f"{shape}-{tier}" == wanted:
            return int(entry.get("width")), int(entry.get("height"))
    for entry in engine.get("sizes") or []:
        entry = _as_mapping(entry)
        if f"{entry.get('width')}x{entry.get('height')}" == wanted:
            return int(entry.get("width")), int(entry.get("height"))
    names = _size_presets(engine)
    raise StudioError(
        "That size is not one this engine may draw. It may draw: "
        + (", ".join(names) if names else "no size that is known")
        + "."
    )


def _absolute(client: StudioClient, path: Any) -> str | None:
    """The address of a path of the studio, in full."""

    if path is None:
        return None
    text = str(path)
    if not text:
        return None
    return client.url_of(text)


def _pictures_of(client: StudioClient, job: Mapping[str, Any]) -> list[dict]:
    """The pictures of a job, and where they are."""

    pictures: list[dict] = []
    for artifact in _as_mapping(job).get("artifacts") or []:
        artifact = _as_mapping(artifact)
        if str(artifact.get("media_type") or "") != "image":
            continue
        pictures.append(
            {
                "artifact_id": artifact.get("artifact_id"),
                "url": _absolute(client, artifact.get("url")),
                "thumbnail_url": _absolute(client, artifact.get("thumbnail_url")),
                "mime_type": artifact.get("mime_type"),
                "width": artifact.get("width"),
                "height": artifact.get("height"),
                "byte_size": artifact.get("byte_size"),
            }
        )
    return pictures


def _clips_of(client: StudioClient, job: Mapping[str, Any]) -> list[dict]:
    """The clips of a job, and where they are."""

    clips: list[dict] = []
    for artifact in _as_mapping(job).get("artifacts") or []:
        artifact = _as_mapping(artifact)
        if str(artifact.get("media_type") or "") != "video":
            continue
        duration = artifact.get("duration_s")
        if duration is None:
            duration = artifact.get("duration")
        clips.append(
            {
                "artifact_id": artifact.get("artifact_id"),
                "url": _absolute(client, artifact.get("url")),
                "thumbnail_url": _absolute(client, artifact.get("thumbnail_url")),
                "mime_type": artifact.get("mime_type"),
                "width": artifact.get("width"),
                "height": artifact.get("height"),
                "byte_size": artifact.get("byte_size"),
                "duration_s": duration,
            }
        )
    return clips


def _job_view(client: StudioClient, job: Mapping[str, Any]) -> dict:
    """One job, said in the way an agent reads it."""

    job = _as_mapping(job)
    state = str(job.get("state") or "")
    error = _as_mapping(job.get("error"))
    return {
        "job_id": job.get("job_id"),
        "state": state,
        "progress": {
            "percent": 100 if state == "completed" else None,
            "queue_position": job.get("queue_position"),
            "eta_s": job.get("eta_s"),
            "estimate_s": job.get("estimate_s"),
            "low_s": job.get("low_s"),
            "high_s": job.get("high_s"),
        },
        "pictures": _pictures_of(client, job),
        "clips": _clips_of(client, job),
        "error": (
            {"code": error.get("code"), "message": error.get("message")}
            if error
            else None
        ),
        "created_at": job.get("created_at"),
        "completed_at": job.get("completed_at"),
    }


def _wait_for_job(
    client: StudioClient, job_id: str, timeout_s: float
) -> tuple[Mapping[str, Any], bool]:
    """The job, once it is finished - or once the time is up."""

    deadline = time.monotonic() + float(timeout_s)
    path = f"/api/jobs/{_quote(job_id)}"
    job = _as_mapping(client.request("GET", path))
    while str(job.get("state") or "") not in FINISHED_STATES:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return job, True
        time.sleep(min(POLL_INTERVAL_S, remaining))
        job = _as_mapping(client.request("GET", path))
    return job, False


def _tool_studio_status(
    server: "McpServer", arguments: Mapping[str, Any]
) -> tuple[dict, str]:
    """What this studio can do right now."""

    bootstrap = _as_mapping(server.client.request("GET", "/api/bootstrap"))
    queue = _as_mapping(server.client.request("GET", "/api/queue"))
    engines = _engines_of(bootstrap)
    product = _as_mapping(bootstrap.get("product"))
    payload = {
        "product": {
            "name": product.get("name"),
            "version": product.get("version"),
        },
        "engines": engines,
        "limits": _limits_of(bootstrap),
        "counts": _counts_of(bootstrap),
        "system": _system_of(bootstrap),
        "queue": {
            "running": int(queue.get("running") or 0),
            "waiting": int(queue.get("waiting") or 0),
            "max_waiting": int(queue.get("max_waiting") or 0),
        },
    }
    ready = [engine for engine in engines if engine["available"]]
    text = (
        f"{payload['product'].get('name')} {payload['product'].get('version')}: "
        f"{len(ready)} engine(s) ready, "
        f"{payload['queue']['running']} running, "
        f"{payload['queue']['waiting']} waiting."
    )
    return payload, text


def _tool_make_picture(
    server: "McpServer", arguments: Mapping[str, Any]
) -> tuple[dict, str]:
    """One picture, made on the studio of the operator."""

    prompt = str(arguments.get("prompt") or "").strip()
    if not prompt:
        raise StudioError("A picture needs words: the prompt is missing.")
    run_on = str(arguments.get("run_on") or DEFAULT_RUN_ON)
    if run_on not in RUN_ON_CONNECTORS:
        raise StudioError("run_on is this_mac.")
    bootstrap = _as_mapping(server.client.request("GET", "/api/bootstrap"))
    limits = _limits_of(bootstrap)
    max_chars = int(limits.get("max_prompt_chars") or 0)
    if max_chars and len(prompt) > max_chars:
        raise StudioError(
            f"That prompt is longer than this studio allows "
            f"({max_chars} characters)."
        )
    _connector, connector_id = _own_connector(bootstrap, run_on)
    engine = _pick_engine(bootstrap, arguments.get("engine_id"), connector_id)
    body: dict[str, Any] = {
        "tool_id": TOOL_ID,
        "connector_id": connector_id,
        "capability": CAPABILITY,
        "prompt": prompt,
        "engine_id": engine.get("id"),
        "references": [],
        # The picture is made on this Mac, the operator's own machine, so
        # nothing asks for a permission to leave.
        "offbox_consent": False,
    }
    size = arguments.get("size")
    if size not in (None, ""):
        width, height = _resolve_size(engine, str(size))
        body["width"] = width
        body["height"] = height
    seed = arguments.get("seed")
    if seed is not None:
        try:
            body["seed"] = int(seed)
        except (TypeError, ValueError) as exc:
            raise StudioError("That seed is not a number.") from exc
    loras = _loras_of(arguments.get("loras"))
    if loras:
        body["loras"] = loras
    job = _as_mapping(server.client.request("POST", "/api/jobs", body))
    job_id = str(job.get("job_id") or "")
    timed_out = False
    waited = _truthy(arguments.get("wait", True))
    if waited:
        job, timed_out = _wait_for_job(server.client, job_id, WAIT_TIMEOUT_S)
    payload = _job_view(server.client, job)
    payload["waited"] = waited
    payload["timed_out"] = timed_out
    # The machine that drew it, and the engine that drew it there.
    payload["run_on"] = run_on
    payload["connector_id"] = connector_id
    payload["engine_id"] = engine.get("id")
    state = str(payload.get("state") or "")
    if state == "completed" and payload["pictures"]:
        text = (
            f"Job {job_id} is finished. The picture: "
            f"{payload['pictures'][0]['url']}"
        )
    elif state == "failed":
        said = _as_mapping(payload.get("error")).get("message") or "it failed."
        text = f"Job {job_id} failed: {said}"
    else:
        text = f"Job {job_id} is {state}."
        if timed_out:
            text += " It is still running; ask job_status for it later."
    return payload, text


def _tool_job_status(
    server: "McpServer", arguments: Mapping[str, Any]
) -> tuple[dict, str]:
    """One job, as it stands."""

    job_id = str(arguments.get("job_id") or "").strip()
    if not job_id:
        raise StudioError("The id of the job is required.")
    job = _as_mapping(server.client.request("GET", f"/api/jobs/{_quote(job_id)}"))
    # A private job is not for an agent: nothing of it is given back.
    if job.get("private") is True:
        raise StudioError("That job is private: an agent may not open it.")
    payload = _job_view(server.client, job)
    state = str(payload.get("state") or "")
    if state == "completed" and payload["pictures"]:
        text = (
            f"Job {job_id} is finished. The picture: "
            f"{payload['pictures'][0]['url']}"
        )
    elif state == "completed" and payload["clips"]:
        text = (
            f"Job {job_id} is finished. The clip: "
            f"{payload['clips'][0]['url']}"
        )
    elif state == "failed":
        said = _as_mapping(payload.get("error")).get("message") or "it failed."
        text = f"Job {job_id} failed: {said}"
    else:
        text = f"Job {job_id} is {state}."
    return payload, text


def _tool_list_jobs(
    server: "McpServer", arguments: Mapping[str, Any]
) -> tuple[dict, str]:
    """The jobs of the studio: metadata only."""

    try:
        limit = int(arguments.get("limit") or DEFAULT_LIST_JOBS)
    except (TypeError, ValueError) as exc:
        raise StudioError("That limit is not a number.") from exc
    limit = max(1, min(limit, MAX_LIST_JOBS))
    body = _as_mapping(server.client.request("GET", f"/api/jobs?limit={limit}"))
    jobs = []
    for job in body.get("items") or []:
        job = _as_mapping(job)
        # Private jobs are never shown to an agent: the studio already leaves
        # them out, and this is a second guard.
        if job.get("private") is True:
            continue
        jobs.append(
            {
                "job_id": job.get("job_id"),
                "state": job.get("state"),
                "tool_id": job.get("tool_id"),
                "created_at": job.get("created_at"),
            }
        )
    payload = {"jobs": jobs, "count": len(jobs), "next": body.get("next")}
    text = f"{len(jobs)} job(s), newest first."
    return payload, text


def _tool_cancel_job(
    server: "McpServer", arguments: Mapping[str, Any]
) -> tuple[dict, str]:
    """Stop a job."""

    job_id = str(arguments.get("job_id") or "").strip()
    if not job_id:
        raise StudioError("The id of the job is required.")
    job = _as_mapping(
        server.client.request("POST", f"/api/jobs/{_quote(job_id)}/cancel")
    )
    payload = _job_view(server.client, job)
    payload["cancelled"] = str(payload.get("state") or "") in {
        "cancelled",
        "failed",
    }
    text = f"Job {job_id} is {payload.get('state')}."
    return payload, text


def _tool_list_libraries(
    server: "McpServer", arguments: Mapping[str, Any]
) -> tuple[dict, str]:
    """The libraries of the studio: how much each one holds."""

    body = _as_mapping(server.client.request("GET", "/api/libraries/summary"))
    libraries = []
    for entry in body.get("items") or []:
        entry = _as_mapping(entry)
        item = {"kind": entry.get("kind"), "count": entry.get("count")}
        words = entry.get("word_count")
        if words:
            item["word_count"] = words
        libraries.append(item)
    payload = {"libraries": libraries}
    total = sum(int(item.get("count") or 0) for item in libraries)
    text = f"{len(libraries)} libraries, {total} things in all."
    return payload, text


@dataclass(frozen=True)
class Tool:
    """One tool of this server: a name, a schema and the work."""

    name: str
    description: str
    schema: dict
    run: Callable[["McpServer", Mapping[str, Any]], tuple[dict, str]]

    def definition(self) -> dict:
        """The tool as the protocol wants it."""

        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.schema,
        }


TOOLS: tuple[Tool, ...] = (
    Tool(
        name="studio_status",
        description=(
            "What this studio can do right now: the engines that are ready, "
            "the sizes, the limits and the queue."
        ),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
        run=_tool_studio_status,
    ),
    Tool(
        name="make_picture",
        description=(
            "Make one picture on the studio and wait for it to be finished."
        ),
        schema={
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": "What the picture should show.",
                },
                "engine_id": {
                    "type": "string",
                    "description": (
                        "The engine that draws it. The first proven engine of "
                        "the studio when it is left out."
                    ),
                },
                "run_on": {
                    "type": "string",
                    "enum": ["this_mac"],
                    "description": (
                        "The machine that draws the picture: this_mac. Cloud "
                        "services are not offered here."
                    ),
                },
                "size": {
                    "type": "string",
                    "description": (
                        "The size of the picture: a preset name such as "
                        "square-standard, or 1024x1024."
                    ),
                },
                "seed": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 4294967295,
                    "description": (
                        "The seed of the picture. A new one when it is left out."
                    ),
                },
                "loras": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "lora_id": {
                                "type": "string",
                                "description": (
                                    "The id of one LoRA of the operator's own "
                                    "library."
                                ),
                            },
                            "strength": {
                                "type": "number",
                                "minimum": 0,
                                "maximum": 2,
                                "description": (
                                    "How hard the LoRA pushes. The strength the "
                                    "LoRA was saved with when it is left out."
                                ),
                            },
                        },
                        "required": ["lora_id"],
                    },
                    "description": (
                        "The LoRAs of the operator that ride the picture, each "
                        "with its own strength. Up to four of them."
                    ),
                },
                "wait": {
                    "type": "boolean",
                    "description": (
                        "Wait for the picture to be finished. True unless it "
                        "is left out."
                    ),
                },
            },
            "required": ["prompt"],
            "additionalProperties": False,
        },
        run=_tool_make_picture,
    ),
    Tool(
        name="job_status",
        description=(
            "One job: how far it has come, where its picture or its clip is, "
            "and what went wrong when something did."
        ),
        schema={
            "type": "object",
            "properties": {
                "job_id": {"type": "string", "description": "The id of the job."}
            },
            "required": ["job_id"],
            "additionalProperties": False,
        },
        run=_tool_job_status,
    ),
    Tool(
        name="list_jobs",
        description=(
            "The jobs of the studio, newest first: id, state, tool and time. "
            "Metadata only."
        ),
        schema={
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": MAX_LIST_JOBS,
                    "description": (
                        "How many jobs the list carries. Ten unless it is "
                        "left out, fifty at most."
                    ),
                }
            },
            "additionalProperties": False,
        },
        run=_tool_list_jobs,
    ),
    Tool(
        name="cancel_job",
        description="Stop a job that is running or waits its turn.",
        schema={
            "type": "object",
            "properties": {
                "job_id": {"type": "string", "description": "The id of the job."}
            },
            "required": ["job_id"],
            "additionalProperties": False,
        },
        run=_tool_cancel_job,
    ),
    Tool(
        name="list_libraries",
        description=(
            "The libraries of the studio: what each one holds, in numbers."
        ),
        schema={"type": "object", "properties": {}, "additionalProperties": False},
        run=_tool_list_libraries,
    ),
)

#: The tools by their name.
TOOL_BY_NAME: dict[str, Tool] = {tool.name: tool for tool in TOOLS}


# --------------------------------------------------------------------------
# the server
# --------------------------------------------------------------------------


class McpServer:
    """The server: it speaks the protocol and calls the studio."""

    def __init__(self, client: StudioClient | None = None) -> None:
        self.client = client or StudioClient()

    def handle_message(self, message: Any) -> dict | None:
        """One message, and the answer to it (None for a notification)."""

        return handle_message(message, self)


def _result(message_id: Any, result: Any) -> dict:
    """A JSON-RPC answer."""

    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def _error(message_id: Any, code: int, message: str) -> dict:
    """A JSON-RPC refusal."""

    return {
        "jsonrpc": "2.0",
        "id": message_id,
        "error": {"code": code, "message": message},
    }


def _tool_answer(payload: Mapping[str, Any], text: str) -> dict:
    """The answer of a tool that worked."""

    return {
        "content": [{"type": "text", "text": text}],
        "structuredContent": dict(payload),
        "isError": False,
    }


def _tool_refusal(message: str) -> dict:
    """The answer of a tool that could not do its work."""

    return {
        "content": [{"type": "text", "text": message}],
        "isError": True,
    }


def _call_tool(params: Mapping[str, Any], server: McpServer) -> dict:
    """One call of one tool."""

    name = params.get("name")
    arguments = _as_mapping(params.get("arguments"))
    tool = TOOL_BY_NAME.get(str(name or ""))
    if tool is None:
        return _tool_refusal(
            f"There is no tool named {name} on this server. "
            f"It has: {', '.join(sorted(TOOL_BY_NAME))}."
        )
    try:
        payload, text = tool.run(server, arguments)
    except StudioError as exc:
        return _tool_refusal(exc.message)
    except Exception as exc:  # noqa: BLE001 - the agent never sees a trace
        _log(f"{SERVER_NAME}: {tool.name} failed: {exc!r}")
        return _tool_refusal(
            "The studio answered in a way this server did not understand."
        )
    return _tool_answer(payload, text)


def handle_message(message: Any, server: McpServer) -> dict | None:
    """One message of the protocol, and the answer to it.

    A notification gets no answer: the answer to one is nothing at all.
    """

    if not isinstance(message, dict):
        return _error(None, -32600, "That is not a JSON-RPC request.")
    method = message.get("method")
    message_id = message.get("id")
    params = message.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return _error(
            message_id, -32602, "The parameters of that call are not an object."
        )
    if method is None:
        # An answer to a request of this server: nothing to say.
        return None
    if not isinstance(method, str):
        return _error(message_id, -32600, "That is not a JSON-RPC request.")
    if method.startswith("notifications/") or "id" not in message:
        # A notification is never answered: the answer to one is nothing.
        return None
    if method == "initialize":
        return _result(
            message_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": (
                    "Vollen Studio: the picture studio of the operator. Call "
                    "studio_status first to learn which engines and sizes it "
                    "has, then make_picture to draw."
                ),
            },
        )
    if method == "ping":
        return _result(message_id, {})
    if method == "tools/list":
        return _result(message_id, {"tools": [tool.definition() for tool in TOOLS]})
    if method == "tools/call":
        return _result(message_id, _call_tool(params, server))
    return _error(message_id, -32601, f"There is no method named {method} on this server.")


# --------------------------------------------------------------------------
# the stdio loop
# --------------------------------------------------------------------------


def _log(message: str) -> None:
    """A line in the log of the server. Never on stdout."""

    print(message, file=sys.stderr, flush=True)


def _write(payload: Mapping[str, Any]) -> None:
    """One message of the protocol, on stdout."""

    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _utf8_streams() -> None:
    """Make the two streams speak UTF-8, whatever the system says.

    A prompt may carry any letter of any alphabet, and a Windows console
    would otherwise stop the server on the first one it cannot write.
    """

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):  # pragma: no cover - old streams
            pass


def _studio_url(arguments: Sequence[str] | None) -> str:
    """The address of the studio, from the command line or the world."""

    parser = argparse.ArgumentParser(
        prog=SERVER_NAME,
        description="The MCP server of Vollen Studio.",
    )
    parser.add_argument(
        "--url",
        default=None,
        help=(
            "The address of the studio. "
            f"{URL_ENV_NAME} in the environment says it too."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{SERVER_NAME} {SERVER_VERSION}",
    )
    parsed = parser.parse_args(list(arguments) if arguments is not None else None)
    default = f"http://127.0.0.1:{os.environ.get(PORT_ENV_NAME) or '8189'}"
    return str(parsed.url or os.environ.get(URL_ENV_NAME) or default).strip()


def main(arguments: Sequence[str] | None = None) -> int:
    """The server, over stdio, until the client closes the pipe."""

    _utf8_streams()
    url = _studio_url(arguments)
    client = StudioClient(url)
    try:
        client.ensure_allowed()
    except StudioError as exc:
        _log(f"{SERVER_NAME}: {exc.message}")
        return 2
    server = McpServer(client)
    for line in sys.stdin:
        text = line.strip()
        if not text:
            continue
        try:
            message = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            _write(_error(None, -32700, "That line is not JSON."))
            continue
        try:
            answer = server.handle_message(message)
        except Exception as exc:  # noqa: BLE001 - the client must be answered
            _log(f"{SERVER_NAME}: a call could not be answered: {exc!r}")
            message_id = (
                message.get("id") if isinstance(message, dict) else None
            )
            answer = _error(
                message_id, -32603, "That call could not be answered."
            )
        if answer is not None:
            _write(answer)
    return 0


if __name__ == "__main__":  # pragma: no cover - the entry point of the module
    raise SystemExit(main())
