"""The settings screen: what it shows, what it may change, and who may
change it.

Nothing here reaches the network and no service is really called. The
restart helper is replaced by a recorder, so that no test ever stops this
Mac.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from studio_mac.api import settings as settings_api
from studio_mac.app import create_app
from studio_mac.config import RUNTIME_ENV_HEADER, Settings
from studio_mac.connectors.declarative_http import DeclarativeHttpConnector
from studio_mac.connectors.local_comfy import LocalComfyConnector
from studio_mac.families import comfy_folder
from studio_mac.families import families as model_families
from studio_mac import refusal_log
from studio_mac.models import ConnectorKind, JobState, MediaType
from studio_mac.machine_advice import MachineFacts
from studio_mac.providers import load_shipped_definitions
from studio_mac.repositories import JobRecord
from studio_mac.workflows import load_template

#: The header every change carries.
HEAD = {"X-Studio-Request": "1"}

#: The template of the picture service, in this checkout.
TEMPLATE = (
    Path(__file__).resolve().parents[2]
    / "studio_mac"
    / "vendor"
    / "qwen21_edit_gguf.api.json"
)


def _queue_a_job(client: TestClient) -> None:
    """A job that runs, so that this Mac is busy.

    The state is one the lane never claims: the job is not waiting for its
    turn, it is running, and nothing here will finish it.
    """

    jobs = client.app.state.jobs
    now = datetime.now(timezone.utc)
    jobs.create(
        JobRecord(
            job_id="job-running",
            tool_id="quick",
            capability="t2i",
            connector_id="local_comfy",
            connector_kind=ConnectorKind.LOCAL,
            media_type=MediaType.IMAGE,
            state=JobState.RUNNING,
            external_id=None,
            request={},
            result=None,
            created_at=now,
            updated_at=now,
            completed_at=None,
            error_code=None,
            error_message=None,
            parent_job_id=None,
            privacy="private",
            offbox_consent_at=None,
        )
    )


# --------------------------------------------------------------------------
# what the screen shows
# --------------------------------------------------------------------------


def test_the_settings_carry_every_part_the_screen_needs(client: TestClient) -> None:
    body = client.get("/api/settings").json()
    for part in ("counts", "limits", "system", "connectors", "models",
                 "preferences", "services", "runtime", "storage", "logs",
                 "about", "service_models"):
        assert part in body, part
    assert body["runtime"]["env_path"].endswith("connectors.env")
    assert body["runtime"]["limits"]["queue_limit"] == 12
    assert body["runtime"]["limits"]["disk_floor_bytes"] == 8 * 1024 * 1024 * 1024
    assert body["storage"]["data_path"]
    assert body["about"]["version"]
    assert body["preferences"]["defaults"]["width"] == 832


def test_every_service_carries_its_name_and_its_key_status(client: TestClient) -> None:
    body = client.get("/api/settings").json()
    services = body["services"]
    assert services
    for service in services:
        assert service["label"]
        assert "present" in service["key"]
        assert "saved_at" in service["key"]
        for field in service["fields"]:
            assert field["name"] in {"enabled", "url", "label", "model", "timeout_s"}
            assert isinstance(field["editable"], bool)


def test_the_settings_never_carry_a_key(client: TestClient) -> None:
    text = json.dumps(client.get("/api/settings").json()).lower()
    assert "api_key" not in text
    assert "authorization" not in text


# --------------------------------------------------------------------------
# the services that carry a key and have no connector of their own
# --------------------------------------------------------------------------

#: The services the studio keeps a key for and cannot send work to.
KEY_ONLY = (
    "civitai",
    "openrouter",
    "fal",
    "replicate",
    "runway",
    "luma",
    "elevenlabs",
    "huggingface",
)


def test_the_key_only_services_are_published_as_such(client: TestClient) -> None:
    """They are services with a key, and the screen may tell them apart."""

    body = client.get("/api/settings").json()
    services = {service["id"]: service for service in body["services"]}
    for service_id in KEY_ONLY:
        entry = services[service_id]
        assert entry["key_only"] is True
        assert entry["working"] is False
        assert entry["needs_key"] is True
        assert entry["label"]
        assert entry["key"] == {"present": False, "saved_at": None}
        assert entry["fields"] == []


def test_a_service_with_a_connector_is_not_key_only(client: TestClient) -> None:
    body = client.get("/api/settings").json()
    services = {service["id"]: service for service in body["services"]}
    assert services["local_comfy"]["key_only"] is False
    assert services["local_comfy"]["working"] is True
    assert services["minimax_describe"]["key_only"] is False


def test_the_settings_never_carry_the_path_of_the_refusal_log(
    client: TestClient,
) -> None:
    """The refusal log is for the operator: the API never names it."""

    text = client.get("/api/settings").text
    assert "refusals.log" not in text
    assert "refusal-log" not in text


def test_the_refusal_log_is_opened_and_never_answered_with(
    client: TestClient, tmp_path, monkeypatch
) -> None:
    """The button opens the log on this machine. The answer says that it
    was opened, and nothing more."""

    log_file = tmp_path / "system-logs" / "Vollen Studio" / "refusals.log"
    monkeypatch.setattr(refusal_log, "log_path", lambda: log_file)

    started: list[list[str]] = []
    options: list[dict] = []

    def fake_popen(command, **kwargs):
        started.append(list(command))
        options.append(dict(kwargs))
        return object()

    monkeypatch.setattr(settings_api.subprocess, "Popen", fake_popen)
    response = client.post("/api/settings/refusal-log/open", headers=HEAD)
    assert response.status_code == 200, response.text
    assert response.json() == {"opened": True}
    assert "refusals.log" not in response.text
    assert str(log_file) not in response.text
    assert started and started[0] == ["/usr/bin/open", "-e", str(log_file)]
    assert options and options[0].get("shell") is not True
    assert log_file.is_file()


def test_a_refusal_log_open_failure_never_answers_with_the_path(
    client: TestClient, tmp_path, monkeypatch
) -> None:
    log_file = tmp_path / "system-logs" / "Vollen Studio" / "refusals.log"
    monkeypatch.setattr(refusal_log, "log_path", lambda: log_file)

    def refuse_open(command, **kwargs):
        raise OSError(f"could not open {log_file}")

    monkeypatch.setattr(settings_api.subprocess, "Popen", refuse_open)
    response = client.post("/api/settings/refusal-log/open", headers=HEAD)
    assert response.status_code == 409
    assert str(log_file) not in response.text
    assert "refusals.log" not in response.text


# --------------------------------------------------------------------------
# the models of the services
# --------------------------------------------------------------------------


def test_the_settings_show_the_models_of_every_service(client: TestClient) -> None:
    body = client.get("/api/settings").json()
    catalogs = {item["service_id"]: item for item in body["service_models"]}

    assert "venice" in catalogs
    venice = catalogs["venice"]
    assert venice["checked"] is False
    engines = [item for item in venice["models"] if item["set_up"]]
    sd35 = [item for item in engines if item["engine_id"] == "venice_sd35"][0]
    assert sd35["price_display"] == "$0.01"
    assert sd35["price_source"] == "manifest"
    assert sd35["operations"] == ["Pictures"]


def _venice_app(
    settings: Settings, handler
) -> FastAPI:
    """A Mac with one service that publishes a list of models."""

    definition = next(
        item for item in load_shipped_definitions() if item.id == "venice"
    )
    connector = DeclarativeHttpConnector(
        definition=definition,
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        api_key="fixture-key",
        custom=False,
    )
    return create_app(settings=settings, connectors=[connector])


def test_the_prices_of_the_provider_are_asked_for_and_answered(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "studio_mac.safe_http.socket.getaddrinfo",
        lambda _host, _port, *_args, **_kwargs: [
            (None, None, None, None, ("93.184.216.34", 0))
        ],
    )
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.params.get("type") == "inpaint":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "seedream-v5-5-edit",
                            "model_spec": {
                                "name": "Seedream 5.5 Edit",
                                "pricing": {"inpaint": {"usd": 0.0255}},
                            },
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "venice-sd35",
                        "model_spec": {
                            "name": "Venice SD 3.5",
                            "pricing": {"generation": {"usd": 0.02}},
                        },
                    },
                    {"id": "venice-new-model"},
                ]
            },
        )

    app = _venice_app(settings, handler)
    with TestClient(app, headers=HEAD) as client:
        answer = client.post(
            "/api/settings/services/venice/models/refresh", json={}
        )

        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert body["service_id"] == "venice"
        models = {item["engine_id"]: item for item in body["models"]}
        # The price of today is shown next to the model.
        assert models["venice_sd35"]["price_display"] == "$0.02"
        assert models["venice_sd35"]["price_source"] == "live"
        assert models["venice_sd35"]["selected"] is True
        # A model of the provider that this studio does not know is shown
        # as it is, and it may not be picked.
        assert models["venice-new-model"]["set_up"] is False
        assert models["venice-new-model"]["selected"] is False
    assert [request.url.params["type"] for request in seen] == ["image", "inpaint"]
    assert all(request.url.path == "/api/v1/models" for request in seen)


def test_a_service_that_publishes_no_list_of_models_says_so(
    client: TestClient,
) -> None:
    answer = client.post(
        "/api/settings/services/local_comfy/models/refresh", json={}
    )

    assert answer.status_code == 422, answer.text


def test_a_service_that_is_not_known_says_so(client: TestClient) -> None:
    answer = client.post(
        "/api/settings/services/nowhere/models/refresh", json={}
    )

    assert answer.status_code == 404, answer.text


def test_the_settings_are_never_kept_in_a_cache(client: TestClient) -> None:
    response = client.get("/api/settings")
    assert response.headers["cache-control"] == "no-store"


# --------------------------------------------------------------------------
# the runtime file
# --------------------------------------------------------------------------


def test_a_change_of_the_runtime_is_written_to_the_file(
    client: TestClient, settings
) -> None:
    response = client.patch(
        "/api/settings/runtime",
        json={"limits": {"queue_limit": 20}},
        headers=HEAD,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["runtime"]["limits"]["queue_limit"] == 20
    assert body["restart_required"] is True

    text = (settings.data_root / "connectors.env").read_text(encoding="utf-8")
    assert text.startswith(RUNTIME_ENV_HEADER)
    assert "STUDIO_MAC_QUEUE_LIMIT=20" in text
    assert oct((settings.data_root / "connectors.env").stat().st_mode)[-3:] == "600"


def test_a_change_of_a_service_is_written_to_the_file(
    client: TestClient, settings
) -> None:
    response = client.patch(
        "/api/settings/runtime",
        json={"services": {"gemini_image": {"enabled": True}}},
        headers=HEAD,
    )
    assert response.status_code == 200
    text = (settings.data_root / "connectors.env").read_text(encoding="utf-8")
    assert "STUDIO_MAC_GEMINI_IMAGE_ENABLED=1" in text


def test_a_disabled_service_leaves_operational_connectors_but_not_settings(
    client: TestClient,
) -> None:
    response = client.patch(
        "/api/settings/runtime",
        json={"services": {"local_comfy": {"enabled": False}}}, headers=HEAD,
    )
    assert response.status_code == 200
    connectors = client.get("/api/bootstrap").json()["connectors"]
    assert "local_comfy" not in {item["id"] for item in connectors}
    services = client.get("/api/settings").json()["services"]
    local = next(item for item in services if item["id"] == "local_comfy")
    assert local["enabled"] is False


def test_a_wrong_address_is_refused(client: TestClient, settings) -> None:
    response = client.patch(
        "/api/settings/runtime",
        json={"services": {"local_comfy": {"url": "http://example.com:8188"}}},
        headers=HEAD,
    )
    assert response.status_code == 400
    assert not (settings.data_root / "connectors.env").exists()


def test_a_private_address_is_accepted(client: TestClient, settings) -> None:
    """The picture service may be another machine of the operator's own."""

    response = client.patch(
        "/api/settings/runtime",
        json={"services": {"local_comfy": {"url": "http://10.0.1.4:8188"}}},
        headers=HEAD,
    )
    assert response.status_code == 200, response.text
    text = (settings.data_root / "connectors.env").read_text(encoding="utf-8")
    assert "STUDIO_MAC_COMFY_URL=http://10.0.1.4:8188" in text
    # A change of the address is used at the next start of this Mac.
    assert response.json()["restart_required"] is True


def test_the_picture_service_of_this_mac_may_be_turned_off(
    client: TestClient, settings
) -> None:
    """The operator who wants the cloud only says so once and keeps it."""

    response = client.patch(
        "/api/settings/runtime",
        json={"services": {"local_comfy": {"enabled": False}}},
        headers=HEAD,
    )
    assert response.status_code == 200, response.text
    text = (settings.data_root / "connectors.env").read_text(encoding="utf-8")
    assert "STUDIO_MAC_COMFY_ENABLED=0" in text
    assert response.json()["restart_required"] is True
    # The settings say that the service is off.
    services = client.get("/api/settings").json()["services"]
    comfy = [item for item in services if item["id"] == "local_comfy"][0]
    assert comfy["enabled"] is False


# --------------------------------------------------------------------------
# the picture service
# --------------------------------------------------------------------------


@pytest.fixture
def remote_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """A client of a Mac whose picture service is on another machine."""

    monkeypatch.setattr(settings_api, "detect_machine", lambda **_kwargs: MachineFacts())
    settings = Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
            "STUDIO_MAC_PORT": "8190",
            "STUDIO_MAC_COMFY_URL": "http://10.0.1.5:8188",
        }
    )
    connector = LocalComfyConnector(
        settings=settings,
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=[])
            )
        ),
        workflow_template=load_template(TEMPLATE),
    )
    app = create_app(settings=settings, connectors=[connector])
    with TestClient(app, base_url="http://localhost") as test_client:
        yield test_client


def test_the_settings_say_where_the_picture_service_is(
    client: TestClient,
) -> None:
    body = client.get("/api/settings").json()
    comfy = body["comfy"]
    assert comfy["mode"] == "local"
    assert comfy["is_remote"] is False
    assert comfy["label"] == "This Mac"
    assert comfy["url"] == "http://127.0.0.1:8188"
    assert comfy["token_present"] is False
    services = {item["id"]: item for item in body["services"]}
    assert services["local_comfy"]["privacy"] == "This Mac"


def test_the_settings_name_the_other_machine(remote_client: TestClient) -> None:
    body = remote_client.get("/api/settings").json()
    comfy = body["comfy"]
    assert comfy["is_remote"] is True
    assert comfy["mode"] == "private"
    assert comfy["host"] == "10.0.1.5"
    assert comfy["label"] == "Your ComfyUI (10.0.1.5)"
    assert comfy["url"] == "http://10.0.1.5:8188"
    services = {item["id"]: item for item in body["services"]}
    assert services["local_comfy"]["privacy"] == "Your ComfyUI (10.0.1.5)"
    assert services["local_comfy"]["label"] == "Your ComfyUI (10.0.1.5)"


def test_the_settings_never_carry_the_token(client: TestClient) -> None:
    text = json.dumps(client.get("/api/settings").json()).lower()
    assert "comfyui_auth_token" not in text
    assert "authorization" not in text


def test_the_connection_test_asks_the_address_that_was_typed(
    client: TestClient, monkeypatch
) -> None:
    """The address in the field is tried, not the one this Mac runs with."""

    asked: list[str] = []

    async def test_connection(url, *, auth_header="", token=""):
        asked.append(url)
        return {
            "ok": True,
            "code": "connected",
            "message": "The picture service answered.",
            "host": "10.0.1.5",
            "latency_ms": 12,
            "missing": [],
        }

    connector = client.app.state.registry.connector("local_comfy")
    monkeypatch.setattr(
        connector, "test_connection", test_connection, raising=False
    )

    response = client.post(
        "/api/settings/comfy/test",
        json={"url": "http://10.0.1.5:8188"},
        headers=HEAD,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["code"] == "connected"
    assert body["host"] == "10.0.1.5"
    assert body["latency_ms"] == 12
    assert asked == ["http://10.0.1.5:8188"]


def test_connection_does_not_send_saved_token_to_another_origin(client: TestClient, monkeypatch) -> None:
    import dataclasses
    from pydantic import SecretStr
    seen = []
    client.app.state.settings = dataclasses.replace(client.app.state.settings, comfy_auth_token=SecretStr("saved-secret"))
    async def test_connection(url, *, auth_header="", token=""):
        seen.append(token)
        return {"ok": True, "code": "connected", "message": "ok"}
    connector = client.app.state.registry.connector("local_comfy")
    monkeypatch.setattr(connector, "test_connection", test_connection, raising=False)
    response = client.post("/api/settings/comfy/test", json={"url": "http://10.0.1.5:8188"}, headers=HEAD)
    assert response.status_code == 200
    assert seen == [""]


def test_connection_may_send_the_token_typed_for_that_request(client: TestClient, monkeypatch) -> None:
    seen = []
    async def test_connection(url, *, auth_header="", token=""):
        seen.append(token)
        return {"ok": True, "code": "connected", "message": "ok"}
    connector = client.app.state.registry.connector("local_comfy")
    monkeypatch.setattr(connector, "test_connection", test_connection, raising=False)
    response = client.post("/api/settings/comfy/test", json={"url": "http://10.0.1.5:8188", "token": "candidate-secret"}, headers=HEAD)
    assert response.status_code == 200
    assert seen == ["candidate-secret"]


def test_connection_uses_loaded_settings_secret_without_calling_macos_security(client: TestClient, monkeypatch) -> None:
    from studio_mac.api import service_keys
    async def forbidden(*args, **kwargs):
        raise AssertionError("the connection test must not invoke /usr/bin/security")
    monkeypatch.setattr(service_keys, "read_keychain_secret", forbidden)
    connector = client.app.state.registry.connector("local_comfy")
    async def test_connection(url, *, auth_header="", token=""):
        return {"ok": True, "code": "connected", "message": "ok"}
    monkeypatch.setattr(connector, "test_connection", test_connection, raising=False)
    response = client.post("/api/settings/comfy/test", json={"url": "http://127.0.0.1:8188"}, headers=HEAD)
    assert response.status_code == 200


def test_the_connection_test_refuses_an_address_outside_the_network(
    client: TestClient, monkeypatch
) -> None:
    response = client.post(
        "/api/settings/comfy/test",
        json={"url": "http://example.com:8188"},
        headers=HEAD,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert body["code"] == "not_allowed"
    assert body["message"]


def test_the_connection_test_needs_the_mark_of_the_page(
    client: TestClient,
) -> None:
    bare = TestClient(client.app)
    response = bare.post(
        "/api/settings/comfy/test", json={"url": "http://127.0.0.1:8188"}
    )
    assert response.status_code == 403


def test_the_connection_test_says_what_came_back(
    client: TestClient, monkeypatch
) -> None:
    async def test_connection(url, *, auth_header="", token=""):
        return {
            "ok": False,
            "code": "missing_nodes",
            "message": "ComfyUI answers, but it is missing files the pictures need.",
            "host": "10.0.1.5",
            "latency_ms": 30,
            "missing": ["UnetLoaderGGUF"],
        }

    connector = client.app.state.registry.connector("local_comfy")
    monkeypatch.setattr(
        connector, "test_connection", test_connection, raising=False
    )
    response = client.post(
        "/api/settings/comfy/test",
        json={"url": "http://10.0.1.5:8188"},
        headers=HEAD,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "missing_nodes"
    assert body["missing"] == ["UnetLoaderGGUF"]


def test_an_unknown_service_is_refused(client: TestClient) -> None:
    response = client.patch(
        "/api/settings/runtime",
        json={"services": {"not_a_service": {"enabled": True}}},
        headers=HEAD,
    )
    assert response.status_code == 400


def test_a_queue_out_of_range_is_refused(client: TestClient) -> None:
    response = client.patch(
        "/api/settings/runtime",
        json={"limits": {"queue_limit": 99}},
        headers=HEAD,
    )
    assert response.status_code in (400, 422)


def test_the_settings_file_lives_in_the_data_root(
    client: TestClient, settings
) -> None:
    """The file is in one place: the data root of this Mac."""

    body = client.get("/api/settings").json()
    assert body["runtime"]["env_path"] == str(
        settings.data_root / "connectors.env"
    )


# --------------------------------------------------------------------------
# the restart
# --------------------------------------------------------------------------


def test_a_busy_mac_is_never_stopped(client: TestClient, monkeypatch) -> None:
    started: list[list[str]] = []
    monkeypatch.setattr(
        settings_api.subprocess, "Popen", lambda argv, **kwargs: started.append(argv)
    )
    _queue_a_job(client)
    response = client.post("/api/settings/restart", json={}, headers=HEAD)
    assert response.status_code == 409
    assert response.json()["code"] == "mac_busy"
    assert started == []


def test_a_quiet_mac_starts_itself_again(client: TestClient, monkeypatch) -> None:
    started: list[dict] = []

    class Recorder:
        def __init__(self, argv, **kwargs):
            started.append({"argv": argv, **kwargs})

    monkeypatch.setattr(settings_api.subprocess, "Popen", Recorder)
    response = client.post("/api/settings/restart", json={}, headers=HEAD)
    assert response.status_code == 202
    assert response.json()["restarting"] is True
    assert len(started) == 1
    assert started[0]["argv"][0] == "/bin/bash"
    assert started[0]["argv"][1].endswith("restart_studio_mac.sh")
    assert started[0]["start_new_session"] is True
    assert started[0]["env"]["STUDIO_MAC_PORT"] == "8190"


# --------------------------------------------------------------------------
# the logs
# --------------------------------------------------------------------------


def test_the_log_is_reported(client: TestClient, settings) -> None:
    body = client.get("/api/settings/logs").json()
    assert body["path"] == str(settings.error_log)
    assert body["size_bytes"] >= 0


def test_the_log_may_be_downloaded(client: TestClient, settings) -> None:
    settings.error_log.parent.mkdir(parents=True, exist_ok=True)
    settings.error_log.write_text("a record\n", encoding="utf-8")
    response = client.get("/api/settings/logs/download")
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    assert "a record" in response.text


def test_the_log_may_be_cleared(client: TestClient, settings) -> None:
    settings.error_log.parent.mkdir(parents=True, exist_ok=True)
    settings.error_log.write_text("a record\n", encoding="utf-8")
    response = client.post("/api/settings/logs/clear", json={}, headers=HEAD)
    assert response.status_code == 200
    assert response.json()["cleared"] is True
    assert settings.error_log.read_text(encoding="utf-8") == ""


# --------------------------------------------------------------------------
# the storage
# --------------------------------------------------------------------------


def test_the_export_preview_counts_what_would_leave(client: TestClient) -> None:
    response = client.post("/api/settings/storage/export-preview", json={}, headers=HEAD)
    assert response.status_code == 200
    body = response.json()
    assert body["pictures"] == 0
    assert body["library"] == 0
    assert body["videos"] == 0


def test_the_delete_preview_counts_what_would_go(client: TestClient) -> None:
    response = client.post("/api/settings/storage/delete-preview", json={}, headers=HEAD)
    assert response.status_code == 200
    body = response.json()
    assert body["pictures"] == 0
    assert body["videos"] == 0


# --------------------------------------------------------------------------
# this machine
# --------------------------------------------------------------------------


def _small_files(settings: Settings) -> dict[str, list[str]]:
    """The files of the small size of every family, by ComfyUI folder."""

    return _files_of_the_size(settings, "small")


def _files_of_the_size(settings: Settings, size: str) -> dict[str, list[str]]:
    """The files of one size of every family, by ComfyUI folder."""

    found: dict[str, list[str]] = {}
    for spec in model_families(settings):
        for tier in spec.tiers:
            if tier.id != size:
                continue
            for file in tier.files:
                names = found.setdefault(comfy_folder(file), [])
                if file.name not in names:
                    names.append(file.name)
    return found


def _comfy_handler(files: dict[str, list[str]]):
    """A picture service that holds the files it is given."""

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/system_stats":
            return httpx.Response(
                200,
                json={
                    "system": {"comfyui_version": "0.46.0"},
                    "devices": [{"name": "Apple M4", "type": "mps"}],
                },
            )
        if path.startswith("/models/"):
            folder = path.split("/models/", 1)[1]
            return httpx.Response(200, json=files.get(folder, []))
        return httpx.Response(200, json={})

    return handler


@pytest.fixture
def files_client(tmp_path: Path) -> Iterator[TestClient]:
    """A client of a Mac whose picture service holds the small sizes."""

    settings = Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
            "STUDIO_MAC_PORT": "8190",
            "STUDIO_MAC_COMFY_MODELS_ROOT": str(tmp_path / "comfy" / "models"),
        }
    )
    connector = LocalComfyConnector(
        settings=settings,
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(_comfy_handler(_small_files(settings)))
        ),
        workflow_template=load_template(TEMPLATE),
    )
    app = create_app(settings=settings, connectors=[connector])
    with TestClient(app, base_url="http://localhost") as test_client:
        yield test_client


@pytest.fixture
def medium_client(tmp_path: Path) -> Iterator[TestClient]:
    """A client of a Mac whose picture service holds one whole bigger size."""

    settings = Settings.from_env(
        {
            "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
            "STUDIO_MAC_PORT": "8190",
            "STUDIO_MAC_COMFY_MODELS_ROOT": str(tmp_path / "comfy" / "models"),
        }
    )
    connector = LocalComfyConnector(
        settings=settings,
        client=httpx.AsyncClient(
            transport=httpx.MockTransport(
                _comfy_handler(_files_of_the_size(settings, "medium"))
            )
        ),
        workflow_template=load_template(TEMPLATE),
    )
    app = create_app(settings=settings, connectors=[connector])
    with TestClient(app, base_url="http://localhost") as test_client:
        yield test_client


def test_the_machine_says_what_this_machine_is(files_client: TestClient) -> None:
    machine = files_client.get("/api/settings").json()["machine"]

    assert isinstance(machine["chip"], str)
    assert machine["memory_gb"] is None or machine["memory_gb"] > 0
    assert machine["disk_free_bytes"] > 0
    assert machine["disk_is_local"] is True
    assert machine["disk_path"]
    assert machine["comfy_version"] == "0.46.0"


def test_the_machine_says_which_files_are_here(files_client: TestClient) -> None:
    machine = files_client.get("/api/settings").json()["machine"]
    families = {entry["id"]: entry for entry in machine["families"]}

    assert families
    for entry in families.values():
        assert entry["installed_size"] == "Small"
        small = next(tier for tier in entry["tiers"] if tier["id"] == "small")
        assert small["complete"] is True
        assert small["partial"] is False
        for file in small["files"]:
            assert file["present"] is True


def test_the_size_here_and_the_size_wanted_are_told_apart(
    files_client: TestClient,
) -> None:
    machine = files_client.get("/api/settings").json()["machine"]

    for entry in machine["families"]:
        assert entry["installed_size"] in {"Small", "Medium", "Full", "Not known"}
        if entry["recommended_size"]:
            assert entry["recommended_tier_id"]
            assert entry["recommended_approx_gb"] > 0
        else:
            assert entry["recommended_tier_id"] == ""


def test_a_recommended_size_is_never_shown_as_installed(
    files_client: TestClient,
) -> None:
    """The recommendation is installed only when its files are there."""

    machine = files_client.get("/api/settings").json()["machine"]

    for entry in machine["families"]:
        if not entry["recommended_installed"]:
            continue
        tier = next(
            tier
            for tier in entry["tiers"]
            if tier["id"] == entry["recommended_tier_id"]
        )
        assert tier["complete"] is True


def test_the_files_of_another_machine_are_on_that_machine(
    remote_client: TestClient,
) -> None:
    machine = remote_client.get("/api/settings").json()["machine"]

    assert machine["disk_is_local"] is False
    assert machine["disk_free_bytes"] is None
    assert machine["disk_path"] == ""
    assert machine["comfy_version"] == ""


def test_a_whole_bigger_size_is_the_size_that_is_here(
    medium_client: TestClient,
) -> None:
    """The size of the files that are there is the size that is complete."""

    machine = medium_client.get("/api/settings").json()["machine"]
    families = {entry["id"]: entry for entry in machine["families"]}

    klein = families["flux2-klein"]
    assert klein["installed_size"] == "Medium"
    medium = next(tier for tier in klein["tiers"] if tier["id"] == "medium")
    assert medium["complete"] is True
    assert medium["partial"] is False
    for file in medium["files"]:
        assert file["present"] is True


def test_a_size_that_is_not_there_is_not_the_size_that_is_here(
    remote_client: TestClient,
) -> None:
    """No file at all means that no size is known to be there."""

    machine = remote_client.get("/api/settings").json()["machine"]

    for entry in machine["families"]:
        assert entry["installed_size"] == "Not known"
        for tier in entry["tiers"]:
            assert tier["complete"] is False
            assert tier["partial"] is False


def test_a_service_that_says_no_version_reports_no_version(
    remote_client: TestClient,
) -> None:
    """The screen says "not reported" and never guesses a version."""

    machine = remote_client.get("/api/settings").json()["machine"]

    assert machine["comfy_version"] == ""


def test_each_cloud_service_links_to_its_console(client: TestClient) -> None:
    """A cloud service carries the provider's console; this Mac does not."""

    body = client.get("/api/settings").json()
    services = {service["id"]: service for service in body["services"]}
    for service_id in ("xai_grok", "openai", "venice", "civitai", "openrouter"):
        if service_id in services:
            assert services[service_id]["console_url"].startswith("https://")
    assert services["local_comfy"]["console_url"] is None


def test_each_keyed_service_links_to_where_a_key_is_made(client: TestClient) -> None:
    """Every service that takes a key names the page where one is made.

    A service with its own key page (OpenAI, OpenRouter) points there, not at
    its usage or billing page; the others fall back to their console. A
    ComfyUI takes no key and carries no link."""

    body = client.get("/api/settings").json()
    services = {service["id"]: service for service in body["services"]}
    # A ComfyUI may carry a token too, but it is a machine of the operator's
    # own, not a provider with a key page: only the cloud services count.
    keyed = [s for s in services.values() if s.get("needs_key") and s.get("kind") == "api"]
    assert keyed, "the settings list no cloud service that takes a key"
    for service in keyed:
        assert (service["key_url"] or "").startswith("https://"), service["id"]
    if "openai" in services:
        assert services["openai"]["key_url"] == "https://platform.openai.com/api-keys"
    if "openrouter" in services:
        assert services["openrouter"]["key_url"] == "https://openrouter.ai/settings/keys"
    if "xai_grok" in services:
        assert services["xai_grok"]["key_url"] == services["xai_grok"]["console_url"]
    assert services["local_comfy"]["key_url"] is None



def test_a_switch_flipped_in_settings_reaches_the_connector(client: TestClient) -> None:
    """A service that started switched off becomes usable once switched on,
    without a restart: the registry hands the switch to the connector."""

    registry = client.app.state.registry
    fake = registry._connectors["xai_grok"]
    calls: list[bool] = []
    fake.use_enabled = calls.append
    response = client.patch(
        "/api/settings/runtime",
        json={"services": {"xai_grok": {"enabled": True}}}, headers=HEAD,
    )
    assert response.status_code == 200, response.text
    client.get("/api/bootstrap")
    assert True in calls


def test_the_grok_connector_takes_the_switch_at_once(settings) -> None:
    import httpx
    from studio_mac.connectors.xai_grok import XaiGrokConnector

    connector = XaiGrokConnector(settings=settings, client=httpx.AsyncClient(),
                                 api_key="xai-test-key", enabled=False)
    assert connector.spec.configured is False
    connector.use_enabled(True)
    assert connector.spec.configured is True
    assert connector._configured() is True
    connector.use_enabled(False)
    assert connector.spec.configured is False
