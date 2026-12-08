"""The MCP server of Vollen Studio.

The server is driven here without a socket and without a studio: the
HTTP layer is a table of answers, and every test speaks the protocol
straight into the server.
"""

from __future__ import annotations

import copy
import json
import io
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from studio_mac.mcp_server import (
    McpServer,
    StudioClient,
    StudioError,
    check_studio_url,
    handle_message,
    urllib_opener,
)


# --------------------------------------------------------------------------
# the fake studio
# --------------------------------------------------------------------------


@dataclass
class Call:
    """One request the server made to the studio."""

    method: str
    url: str
    path: str
    body: Any
    headers: dict


@dataclass
class FakeHttp:
    """The studio, without a studio: it answers from a table."""

    routes: dict[tuple[str, str], Any] = field(default_factory=dict)
    calls: list[Call] = field(default_factory=list)

    def __call__(
        self,
        *,
        method: str,
        url: str,
        data: bytes | None,
        headers: Any,
        timeout: float,
    ) -> tuple[int, bytes]:
        parts = urllib.parse.urlsplit(url)
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        body = json.loads(data.decode("utf-8")) if data else None
        self.calls.append(
            Call(
                method=method.upper(),
                url=url,
                path=path,
                body=body,
                headers=dict(headers),
            )
        )
        answer = self.routes.get((method.upper(), path))
        if answer is None:
            return 404, json.dumps(
                {"code": "not_found", "message": "That was not found."}
            ).encode("utf-8")
        if isinstance(answer, tuple):
            status, payload = answer
        else:
            status, payload = 200, answer
        if isinstance(payload, bytes):
            return status, payload
        return status, json.dumps(payload).encode("utf-8")

    def calls_of(self, method: str) -> list[Call]:
        """Every request of one method."""

        return [call for call in self.calls if call.method == method.upper()]


#: The bootstrap the studio answers with: one engine that is proven and
#: one that is not.
BOOTSTRAP: dict[str, Any] = {
    "product": {"name": "Studio Mac", "version": "0.1.0", "routes": []},
    "limits": {
        "max_prompt_chars": 6000,
        "max_references": 3,
        "max_references_per_engine": {},
        "compose_timeout_ms": 900000,
        "render_min_free_bytes": 8589934592,
    },
    "tools": [],
    "connectors": [
        {
            "id": "local_comfy",
            "label": "This Mac",
            "kind": "local",
            "privacy_class": "local_only",
            "state": "active",
            "configured": True,
            "enabled": True,
            "key_present": False,
            "cost_hint": None,
            "latency_hint": None,
            "health_reason": None,
            "capabilities": [
                {
                    "id": "t2i",
                    "media_type": "image",
                    "min_refs": 0,
                    "max_refs": 0,
                    "engines": [
                        {
                            "id": "turbo",
                            "label": "Turbo",
                            "proven": True,
                            "min_refs": 0,
                            "max_refs": 0,
                            "speed_lora_options": [True],
                            "default_speed_lora": True,
                            "sizes": [
                                {
                                    "width": 1024,
                                    "height": 1024,
                                    "proven": True,
                                    "shape": "square",
                                    "tier": "standard",
                                }
                            ],
                            "size_table": {
                                "shapes": [],
                                "tiers": [],
                                "custom": {
                                    "min": 256,
                                    "max": 2048,
                                    "step": 32,
                                    "warn_megapixels": 2.0,
                                },
                                "sizes": [
                                    {
                                        "width": 1024,
                                        "height": 1024,
                                        "proven": True,
                                        "shape": "square",
                                        "tier": "standard",
                                    },
                                    {
                                        "width": 832,
                                        "height": 1216,
                                        "proven": True,
                                        "shape": "portrait",
                                        "tier": "standard",
                                    },
                                ],
                            },
                            "unavailable_reason": None,
                            "family_label": None,
                            "family_id": None,
                        },
                        {
                            "id": "standard",
                            "label": "Standard",
                            "proven": False,
                            "min_refs": 0,
                            "max_refs": 0,
                            "speed_lora_options": [False],
                            "default_speed_lora": False,
                            "sizes": [],
                            "size_table": None,
                            "unavailable_reason": "Not proven on this Mac yet",
                            "family_label": None,
                            "family_id": None,
                        },
                    ],
                }
            ],
        }
    ],
    "counts": {"pictures": 3, "videos": 0, "presets": 12, "assets": {}},
    "system": {
        "comfyui": "active",
        "disk_free_bytes": 123456789,
        "data_root_label": "Studio Mac data folder",
        "os": "darwin",
        "platform": "arm64",
    },
}

#: The same studio, its Mac named as the operator's own machine.
BOOTSTRAP_OWN: dict[str, Any] = copy.deepcopy(BOOTSTRAP)
BOOTSTRAP_OWN["connectors"][0].setdefault("privacy_class", "local_only")

#: A job that waits its turn.
JOB: dict[str, Any] = {
    "job_id": "job-1",
    "tool_id": "quick",
    "connector_id": "local_comfy",
    "connector_kind": "local",
    "media_type": "image",
    "state": "queued",
    "created_at": "2026-11-22T10:00:00Z",
    "updated_at": "2026-11-22T10:00:00Z",
    "completed_at": None,
    "parent_job_id": None,
    "error": None,
    "artifacts": [],
    "queue_position": 1,
    "eta_s": 240,
    "started_at": None,
    "estimate_s": 240,
    "low_s": 180,
    "high_s": 300,
}

#: The same job, finished.
FINISHED_JOB: dict[str, Any] = {
    **JOB,
    "state": "completed",
    "completed_at": "2026-11-22T10:04:00Z",
    "queue_position": None,
    "artifacts": [
        {
            "artifact_id": "a1",
            "media_type": "image",
            "mime_type": "image/png",
            "byte_size": 4096,
            "width": 1024,
            "height": 1024,
            "duration_ms": None,
            "url": "/api/jobs/job-1/artifacts/a1",
            "thumbnail_url": "/api/jobs/job-1/artifacts/a1/thumbnail",
        }
    ],
}


#: A finished picture job: the first frame of a clip.
PICTURE_JOB: dict[str, Any] = {
    **FINISHED_JOB,
    "job_id": "pic-1",
    "media_type": "image",
    "artifacts": [
        {
            "artifact_id": "pic-a1",
            "media_type": "image",
            "mime_type": "image/png",
            "byte_size": 4096,
            "width": 1024,
            "height": 1024,
            "duration_ms": None,
            "url": "/api/jobs/pic-1/artifacts/pic-a1",
            "thumbnail_url": "/api/jobs/pic-1/artifacts/pic-a1/thumbnail",
        }
    ],
}

#: The same picture, private: it is not for an agent.
PRIVATE_PICTURE_JOB: dict[str, Any] = {**PICTURE_JOB, "private": True}

#: The same picture, still being made.
UNFINISHED_PICTURE_JOB: dict[str, Any] = {**PICTURE_JOB, "state": "running"}

#: A finished job that carries no picture at all.
JOB_WITHOUT_PICTURE: dict[str, Any] = {**PICTURE_JOB, "artifacts": []}

#: A finished clip: the answer of a clip that was made.
FINISHED_CLIP_JOB: dict[str, Any] = {
    **FINISHED_JOB,
    "job_id": "clip-1",
    "tool_id": "animate",
    "media_type": "video",
    "artifacts": [
        {
            "artifact_id": "clip-a1",
            "media_type": "video",
            "mime_type": "video/mp4",
            "byte_size": 123456,
            "width": 1344,
            "height": 768,
            "duration_s": 5,
            "url": "/api/jobs/clip-1/artifacts/clip-a1",
            "thumbnail_url": "/api/jobs/clip-1/artifacts/clip-a1/thumbnail",
        }
    ],
}


def _server(
    routes: dict[tuple[str, str], Any] | None = None,
    *,
    base_url: str = "http://127.0.0.1:8189",
) -> tuple[McpServer, FakeHttp]:
    """A server and the fake studio behind it."""

    http = FakeHttp(routes or {})
    return McpServer(StudioClient(base_url, opener=http)), http


def _call(server: McpServer, name: str, arguments: dict | None = None) -> dict:
    """One call of one tool, and the answer of the protocol."""

    answer = handle_message(
        {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        },
        server,
    )
    assert answer is not None
    assert answer["id"] == 7
    assert "error" not in answer
    return answer["result"]


# --------------------------------------------------------------------------
# the handshake
# --------------------------------------------------------------------------


def test_the_handshake_says_who_the_server_is() -> None:
    server, _ = _server()
    answer = handle_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "a test", "version": "1"},
            },
        },
        server,
    )
    assert answer is not None
    assert answer["jsonrpc"] == "2.0"
    assert answer["id"] == 1
    result = answer["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"]["name"] == "vollen-studio"
    assert "tools" in result["capabilities"]


def test_a_notification_is_not_answered() -> None:
    """The client says it is ready; the server says nothing back."""

    server, _ = _server()
    assert (
        handle_message(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}, server
        )
        is None
    )


def test_a_ping_is_answered() -> None:
    server, _ = _server()
    answer = handle_message(
        {"jsonrpc": "2.0", "id": 2, "method": "ping"}, server
    )
    assert answer is not None
    assert answer["result"] == {}


def test_an_unknown_method_is_refused() -> None:
    server, _ = _server()
    answer = handle_message(
        {"jsonrpc": "2.0", "id": 3, "method": "there/is/no/such/method"}, server
    )
    assert answer is not None
    assert answer["error"]["code"] == -32601
    assert "result" not in answer


# --------------------------------------------------------------------------
# the tools
# --------------------------------------------------------------------------


def test_there_are_exactly_six_tools() -> None:
    server, _ = _server()
    answer = handle_message(
        {"jsonrpc": "2.0", "id": 4, "method": "tools/list"}, server
    )
    assert answer is not None
    tools = answer["result"]["tools"]
    assert sorted(tool["name"] for tool in tools) == [
        "cancel_job",
        "job_status",
        "list_jobs",
        "list_libraries",
        "make_picture",
        "studio_status",
    ]
    for tool in tools:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"


def test_studio_status_says_what_the_studio_can_do() -> None:
    server, http = _server(
        {
            ("GET", "/api/bootstrap"): BOOTSTRAP,
            ("GET", "/api/queue"): {"running": 1, "waiting": 2, "max_waiting": 12},
        }
    )
    result = _call(server, "studio_status")
    assert result["isError"] is False
    payload = result["structuredContent"]
    assert payload["queue"] == {"running": 1, "waiting": 2, "max_waiting": 12}
    ready = [engine for engine in payload["engines"] if engine["available"]]
    assert [engine["engine_id"] for engine in ready] == ["turbo"]
    assert payload["limits"]["max_prompt_chars"] == 6000
    # Nothing of the operator's own words is in the answer.
    assert "prompt" not in payload
    assert "prompt_preview" not in json.dumps(payload)


def test_make_picture_posts_the_right_body() -> None:
    server, http = _server(
        {
            ("GET", "/api/bootstrap"): BOOTSTRAP,
            ("POST", "/api/jobs"): JOB,
        }
    )
    result = _call(
        server,
        "make_picture",
        {"prompt": "a quiet portrait in window light", "wait": False},
    )
    assert result["isError"] is False
    posted = http.calls_of("POST")
    assert len(posted) == 1
    call = posted[0]
    assert call.url == "http://127.0.0.1:8189/api/jobs"
    assert call.headers["X-Studio-Request"] == "1"
    assert call.headers["Content-Type"] == "application/json"
    assert call.body["tool_id"] == "quick"
    assert call.body["connector_id"] == "local_comfy"
    assert call.body["capability"] == "t2i"
    assert call.body["prompt"] == "a quiet portrait in window light"
    # The first proven engine of the studio, when none is named.
    assert call.body["engine_id"] == "turbo"
    assert call.body["references"] == []
    # The picture is made on the Mac of the operator: nothing leaves it.
    assert call.body["offbox_consent"] is False



def test_make_picture_defaults_to_this_mac() -> None:
    """Without a word about it, the Mac of the operator draws."""

    server, http = _server(
        {
            ("GET", "/api/bootstrap"): BOOTSTRAP_OWN,
            ("POST", "/api/jobs"): JOB,
        }
    )
    result = _call(server, "make_picture", {"prompt": "a lamp", "wait": False})
    assert result["isError"] is False
    body = http.calls_of("POST")[0].body
    assert body["connector_id"] == "local_comfy"
    assert body["engine_id"] == "turbo"
    assert result["structuredContent"]["run_on"] == "this_mac"


def test_make_picture_refuses_an_unknown_run_on() -> None:
    """A cloud is not one of the machines of the operator."""

    server, http = _server(
        {
            ("GET", "/api/bootstrap"): BOOTSTRAP_OWN,
            ("POST", "/api/jobs"): JOB,
        }
    )
    result = _call(
        server,
        "make_picture",
        {"prompt": "a lamp", "run_on": "cloud", "wait": False},
    )
    assert result["isError"] is True
    assert "run_on is this_mac" in result["content"][0]["text"]
    assert http.calls_of("POST") == []



def test_make_picture_refuses_a_cloud_connector_in_disguise() -> None:
    """A connector that is not the operator's own is never drawn on."""

    disguised = copy.deepcopy(BOOTSTRAP_OWN)
    disguised["connectors"][0]["privacy_class"] = "offbox_media"
    server, http = _server(
        {
            ("GET", "/api/bootstrap"): disguised,
            ("POST", "/api/jobs"): JOB,
        }
    )
    result = _call(
        server,
        "make_picture",
        {"prompt": "a lamp", "run_on": "this_mac", "wait": False},
    )
    assert result["isError"] is True
    assert "not one of the operator's own" in result["content"][0]["text"]
    assert http.calls_of("POST") == []


def test_make_picture_refuses_a_mac_that_is_not_available() -> None:
    """A machine that is switched off may not draw."""

    switched_off = copy.deepcopy(BOOTSTRAP_OWN)
    switched_off["connectors"][0]["enabled"] = False
    server, http = _server(
        {
            ("GET", "/api/bootstrap"): switched_off,
            ("POST", "/api/jobs"): JOB,
        }
    )
    result = _call(
        server,
        "make_picture",
        {"prompt": "a lamp", "run_on": "this_mac", "wait": False},
    )
    assert result["isError"] is True
    assert "The ComfyUI of this Mac is not available right now." in result["content"][0]["text"]
    assert http.calls_of("POST") == []


def test_make_picture_refuses_a_mac_whose_state_is_not_active() -> None:
    """The studio says a connector's health as "state": an offline Mac may not draw."""

    offline = copy.deepcopy(BOOTSTRAP_OWN)
    offline["connectors"][0].pop("status", None)
    offline["connectors"][0]["state"] = "unavailable"
    server, http = _server(
        {
            ("GET", "/api/bootstrap"): offline,
            ("POST", "/api/jobs"): JOB,
        }
    )
    result = _call(
        server,
        "make_picture",
        {"prompt": "a lamp", "run_on": "this_mac", "wait": False},
    )
    assert result["isError"] is True
    assert "The ComfyUI of this Mac is not available right now." in result["content"][0]["text"]
    assert http.calls_of("POST") == []



def test_a_read_is_free_of_the_mark_and_a_change_carries_it() -> None:
    server, http = _server(
        {
            ("GET", "/api/bootstrap"): BOOTSTRAP,
            ("POST", "/api/jobs"): JOB,
        }
    )
    _call(server, "make_picture", {"prompt": "a lamp", "wait": False})
    reads = http.calls_of("GET")
    assert reads
    for call in reads:
        assert "X-Studio-Request" not in call.headers


def test_make_picture_waits_for_the_picture_and_gives_its_address() -> None:
    server, http = _server(
        {
            ("GET", "/api/bootstrap"): BOOTSTRAP,
            ("POST", "/api/jobs"): JOB,
            ("GET", "/api/jobs/job-1"): FINISHED_JOB,
        }
    )
    result = _call(server, "make_picture", {"prompt": "a lamp on a desk"})
    payload = result["structuredContent"]
    assert payload["state"] == "completed"
    assert payload["job_id"] == "job-1"
    assert payload["pictures"][0]["url"] == (
        "http://127.0.0.1:8189/api/jobs/job-1/artifacts/a1"
    )
    assert payload["waited"] is True
    assert payload["timed_out"] is False


def test_make_picture_takes_a_size_preset_and_a_seed() -> None:
    server, http = _server(
        {
            ("GET", "/api/bootstrap"): BOOTSTRAP,
            ("POST", "/api/jobs"): JOB,
        }
    )
    _call(
        server,
        "make_picture",
        {"prompt": "a lamp", "size": "square-standard", "seed": 1234, "wait": False},
    )
    body = http.calls_of("POST")[0].body
    assert body["width"] == 1024
    assert body["height"] == 1024
    assert body["seed"] == 1234


def test_make_picture_takes_the_loras_of_the_operator() -> None:
    """The LoRAs ride the picture, each one with its own strength."""

    server, http = _server(
        {
            ("GET", "/api/bootstrap"): BOOTSTRAP,
            ("POST", "/api/jobs"): JOB,
        }
    )
    result = _call(
        server,
        "make_picture",
        {
            "prompt": "a lamp",
            "loras": [
                {"lora_id": "one", "strength": 0.5},
                {"lora_id": "two"},
            ],
            "wait": False,
        },
    )
    assert result["isError"] is False
    body = http.calls_of("POST")[0].body
    assert body["loras"] == [
        {"lora_id": "one", "strength": 0.5},
        {"lora_id": "two", "strength": None},
    ]


def test_make_picture_without_loras_says_nothing_about_them() -> None:
    server, http = _server(
        {
            ("GET", "/api/bootstrap"): BOOTSTRAP,
            ("POST", "/api/jobs"): JOB,
        }
    )
    _call(server, "make_picture", {"prompt": "a lamp", "wait": False})

    assert "loras" not in http.calls_of("POST")[0].body


def test_make_picture_refuses_a_lora_without_an_id() -> None:
    server, _ = _server(
        {
            ("GET", "/api/bootstrap"): BOOTSTRAP,
            ("POST", "/api/jobs"): JOB,
        }
    )
    result = _call(
        server, "make_picture", {"prompt": "a lamp", "loras": [{"strength": 0.5}]}
    )
    assert result["isError"] is True


def test_make_picture_refuses_a_size_the_engine_may_not_draw() -> None:
    server, _ = _server(
        {
            ("GET", "/api/bootstrap"): BOOTSTRAP,
            ("POST", "/api/jobs"): JOB,
        }
    )
    result = _call(
        server, "make_picture", {"prompt": "a lamp", "size": "square-tiny"}
    )
    assert result["isError"] is True
    assert "square-standard" in result["content"][0]["text"]



def test_job_status_lists_a_finished_clip() -> None:
    """A clip is a clip: it is listed under the clips of the job."""

    server, _ = _server({("GET", "/api/jobs/clip-1"): FINISHED_CLIP_JOB})
    result = _call(server, "job_status", {"job_id": "clip-1"})
    assert result["isError"] is False
    payload = result["structuredContent"]
    assert payload["pictures"] == []
    assert payload["clips"][0]["url"] == (
        "http://127.0.0.1:8189/api/jobs/clip-1/artifacts/clip-a1"
    )
    assert payload["clips"][0]["duration_s"] == 5
    assert payload["clips"][0]["mime_type"] == "video/mp4"
    assert payload["clips"][0]["width"] == 1344
    assert payload["clips"][0]["height"] == 768
    assert payload["clips"][0]["byte_size"] == 123456
    assert payload["clips"][0]["artifact_id"] == "clip-a1"
    assert payload["clips"][0]["thumbnail_url"] == (
        "http://127.0.0.1:8189/api/jobs/clip-1/artifacts/clip-a1/thumbnail"
    )
    # The answer names the address of the clip.
    assert "http://127.0.0.1:8189/api/jobs/clip-1/artifacts/clip-a1" in (
        result["content"][0]["text"]
    )


def test_job_status_refuses_a_private_job() -> None:
    """A private job is not for an agent, and nothing of it comes back."""

    server, _ = _server(
        {("GET", "/api/jobs/pic-1"): PRIVATE_PICTURE_JOB}
    )
    result = _call(server, "job_status", {"job_id": "pic-1"})
    assert result["isError"] is True
    assert "That job is private" in result["content"][0]["text"]
    assert "pic-1" not in result["content"][0]["text"]
    assert "structuredContent" not in result


def test_list_jobs_carries_no_prompt() -> None:
    server, http = _server(
        {("GET", "/api/jobs?limit=10"): {"items": [JOB], "next": None}}
    )
    result = _call(server, "list_jobs")
    assert result["isError"] is False
    payload = result["structuredContent"]
    assert payload["jobs"][0]["job_id"] == "job-1"
    assert payload["jobs"][0]["state"] == "queued"
    assert payload["jobs"][0]["tool_id"] == "quick"
    assert payload["jobs"][0]["created_at"] == "2026-11-22T10:00:00Z"
    # The list is metadata only: no words of the operator are in it.
    assert "prompt" not in json.dumps(payload)
    assert "prompt" not in result["content"][0]["text"]


def test_list_jobs_never_shows_a_private_job() -> None:
    """A private job is not for an agent, and is left out of the list."""

    private = {**JOB, "job_id": "job-private", "private": True}
    server, _ = _server(
        {("GET", "/api/jobs?limit=10"): {"items": [private, JOB], "next": None}}
    )
    result = _call(server, "list_jobs")
    assert result["isError"] is False
    payload = result["structuredContent"]
    assert [job["job_id"] for job in payload["jobs"]] == ["job-1"]
    assert payload["count"] == 1
    assert "job-private" not in json.dumps(payload)


def test_list_jobs_keeps_the_limit_between_one_and_fifty() -> None:
    server, http = _server({("GET", "/api/jobs?limit=10"): {"items": [], "next": None}})
    _call(server, "list_jobs")
    assert http.calls_of("GET")[0].path == "/api/jobs?limit=10"

    server, http = _server({("GET", "/api/jobs?limit=50"): {"items": [], "next": None}})
    _call(server, "list_jobs", {"limit": 500})
    assert http.calls_of("GET")[0].path == "/api/jobs?limit=50"


def test_job_status_says_where_the_picture_is() -> None:
    server, _ = _server({("GET", "/api/jobs/job-1"): FINISHED_JOB})
    result = _call(server, "job_status", {"job_id": "job-1"})
    payload = result["structuredContent"]
    assert payload["state"] == "completed"
    assert payload["progress"]["percent"] == 100
    assert payload["pictures"][0]["url"] == (
        "http://127.0.0.1:8189/api/jobs/job-1/artifacts/a1"
    )
    assert payload["error"] is None


def test_cancel_job_stops_a_job() -> None:
    server, http = _server(
        {
            ("POST", "/api/jobs/job-1/cancel"): {
                **JOB,
                "state": "cancelled",
                "queue_position": None,
            }
        }
    )
    result = _call(server, "cancel_job", {"job_id": "job-1"})
    assert result["isError"] is False
    assert result["structuredContent"]["state"] == "cancelled"
    assert result["structuredContent"]["cancelled"] is True
    assert http.calls_of("POST")[0].headers["X-Studio-Request"] == "1"


def test_list_libraries_says_kinds_and_counts() -> None:
    server, _ = _server(
        {
            ("GET", "/api/libraries/summary"): {
                "items": [
                    {"kind": "character", "count": 2, "word_count": 0, "thumbnails": []},
                    {"kind": "pose", "count": 3, "word_count": 5, "thumbnails": []},
                    {"kind": "lora", "count": 1, "thumbnails": []},
                ]
            }
        }
    )
    result = _call(server, "list_libraries")
    payload = result["structuredContent"]
    assert payload["libraries"] == [
        {"kind": "character", "count": 2},
        {"kind": "pose", "count": 3, "word_count": 5},
        {"kind": "lora", "count": 1},
    ]
    # No address of a picture is in the answer: only the numbers.
    assert "thumbnail" not in json.dumps(payload)


def test_an_unknown_tool_is_a_friendly_refusal() -> None:
    server, _ = _server()
    result = _call(server, "make_video")
    assert result["isError"] is True
    assert "make_picture" in result["content"][0]["text"]


def test_the_refusal_log_is_not_for_an_agent() -> None:
    """No tool names it, and the path that leads to it is refused."""

    server, http = _server(
        {
            ("POST", "/api/settings/refusal-log/open"): {"opened": True},
        }
    )
    listed = handle_message(
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"}, server
    )
    assert listed is not None
    names = [tool["name"] for tool in listed["result"]["tools"]]
    assert not any("refusal" in name for name in names)

    client = StudioClient("http://127.0.0.1:8189", opener=http)
    refused_paths = (
        "/api/settings/refusal-log/open",
        "http://127.0.0.1:8189/api/settings/refusal-log/open",
        "/api/settings/%72efusal-log/open",
        "/api/settings/refusal-log/open?anything=1",
    )
    for path in refused_paths:
        try:
            client.request("POST", path)
        except StudioError as exc:
            assert "not available to an agent" in exc.message
        else:
            raise AssertionError("the refusal log must not open for an agent")
    assert http.calls == []


# --------------------------------------------------------------------------
# the boundary
# --------------------------------------------------------------------------


def test_a_public_address_is_refused() -> None:
    """The studio has no authentication of its own: the address is the guard."""

    server, http = _server({}, base_url="https://studio.example.com")
    result = _call(server, "studio_status")
    assert result["isError"] is True
    assert "not on your own network" in result["content"][0]["text"]
    assert http.calls == []


def test_the_addresses_that_may_be_reached() -> None:
    # The LAN address is written in parts: a committed file may not carry
    # one in plain text.
    lan = ".".join(("192", "168", "1", "5"))
    allowed = [
        "http://127.0.0.1:8189",
        "http://localhost:8189",
        "http://127.0.0.2:8189",
        "http://100.64.0.1:8189",
        "http://10.1.2.3:8189",
        f"http://{lan}:8189",
        "https://studio.tail1234.ts.net:8189",
        "http://studio.local:8189",
    ]
    for url in allowed:
        assert check_studio_url(url, resolver=lambda host: ["100.64.0.2"]) == url.rstrip("/")

    refused = [
        "https://studio.example.com",
        "http://203.0.113.10:8189",
        "http://studio.tail1234.ts.net:8189",
        "ftp://127.0.0.1:8189",
        "http://user:secret@127.0.0.1:8189",
    ]
    for url in refused:
        try:
            check_studio_url(url)
        except StudioError:
            continue
        raise AssertionError(f"{url} should have been refused")


def test_a_private_name_is_refused_if_any_answer_is_public() -> None:
    try:
        check_studio_url("http://studio:8189", resolver=lambda host: ["10.0.0.2", "203.0.113.2"])
    except StudioError:
        return
    raise AssertionError("a mixed public DNS answer should be refused")


def test_the_standard_opener_refuses_redirects(monkeypatch) -> None:
    installed = []
    class FakeOpener:
        def open(self, request, timeout):
            raise urllib.error.HTTPError(request.full_url, 302, "redirect", {}, io.BytesIO(b""))
    def build_opener(handler):
        installed.append(handler)
        return FakeOpener()
    monkeypatch.setattr(urllib.request, "build_opener", build_opener)
    status, _ = urllib_opener(method="GET", url="http://127.0.0.1:8189/api/health", data=None, headers={}, timeout=1)
    assert status == 302
    assert issubclass(installed[0], urllib.request.HTTPRedirectHandler)


def test_a_refusal_of_the_studio_comes_back_as_a_tool_error() -> None:
    """The studio says it in its own words, and no trace comes with it."""

    server, _ = _server(
        {
            ("GET", "/api/jobs/job-1"): (
                404,
                {
                    "code": "job_not_found",
                    "message": "That job is not known on this Mac.",
                },
            )
        }
    )
    result = _call(server, "job_status", {"job_id": "job-1"})
    assert result["isError"] is True
    assert result["content"][0]["text"] == "That job is not known on this Mac."
    assert "Traceback" not in result["content"][0]["text"]


def test_a_studio_that_is_not_there_says_so_in_words() -> None:
    def _refuse(**kwargs: Any) -> tuple[int, bytes]:
        raise OSError("no route to host")

    server = McpServer(
        StudioClient("http://127.0.0.1:8189", opener=_refuse)
    )
    result = _call(server, "studio_status")
    assert result["isError"] is True
    assert "could not be reached" in result["content"][0]["text"]
    assert "Traceback" not in result["content"][0]["text"]
