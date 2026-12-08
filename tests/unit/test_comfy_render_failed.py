"""A render ComfyUI stopped with an error names the machine it ran on."""

from __future__ import annotations

import dataclasses
import time

import pytest

import httpx

from studio_mac.config import Settings
from studio_mac.connectors import local_comfy
from studio_mac.connectors.local_comfy import LocalComfyConnector
from studio_mac.connectors.base import SubmitResult

ERROR_HISTORY = {
    "p1": {
        "status": {
            "status_str": "error",
            "completed": False,
            "messages": [
                ["execution_start", {"prompt_id": "p1"}],
                [
                    "execution_error",
                    {
                        "prompt_id": "p1",
                        "node_id": "3",
                        "node_type": "CLIPTextEncode",
                        "exception_type": "IndexError",
                        "exception_message": "list index out of range",
                    },
                ],
            ],
        },
        "outputs": {},
    }
}


def _machine(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/history/p1":
        return httpx.Response(200, json=ERROR_HISTORY)
    return httpx.Response(200, json={})


def _service(settings: Settings, *, remote: bool) -> LocalComfyConnector:
    resolved = dataclasses.replace(
        settings,
        comfy_base_url="http://127.0.0.1:18188" if remote else settings.comfy_base_url,
        comfy_is_remote=remote,
    )
    return LocalComfyConnector(
        settings=resolved,
        client=httpx.AsyncClient(transport=httpx.MockTransport(_machine)),
    )


class _Log:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def error(self, message: str, *args: object) -> None:
        self.lines.append(message % args)

    def __getattr__(self, _name: str):
        return lambda *a, **k: None


async def test_a_render_error_names_the_service_and_logs_the_cause(
    settings: Settings, monkeypatch
) -> None:
    log = _Log()
    monkeypatch.setattr(local_comfy, "LOGGER", log)

    result = await _service(settings, remote=True).poll("p1")

    assert result.state == "failed"
    assert result.error_code == "render_failed"
    assert result.error_message == (
        "Your ComfyUI (127.0.0.1) ran into an error with that job. Try again. "
        "Your ComfyUI (127.0.0.1) stopped at CLIPTextEncode: list index out of range"
    )
    assert "on this Mac" not in result.error_message
    assert "IndexError" not in result.error_message
    assert any(
        "prompt=p1" in line
        and "CLIPTextEncode" in line
        and "IndexError" in line
        and "list index out of range" in line
        for line in log.lines
    )


async def test_a_local_render_error_names_this_mac(settings: Settings) -> None:
    result = await _service(settings, remote=False).poll("p1")

    assert result.error_code == "render_failed"
    assert result.error_message == (
        "This Mac ran into an error with that job. Try again. "
        "This Mac stopped at CLIPTextEncode: list index out of range"
    )


@pytest.mark.parametrize("remote", [False, True])
def test_execution_detail_keeps_only_safe_short_text(settings, remote):
    connector = _service(settings, remote=remote)
    result = connector._render_failed("p1", {"messages": [["execution_error", {
        "node_type": "SamplerCustomAdvanced",
        "exception_message": (
            'Cannot read "/home/Someone/private folder/model.bin" or '
            r'C:\Users\Someone\model.bin; shape is invalid.'
            '\nprompt: do not show these words\n' + 'x' * 400
        ),
        "prompt": "A separate private prompt",
        "traceback": ["Do not show the traceback"],
    }]]})
    cause = result.error_message.split("stopped at ", 1)[1]
    assert len(cause) <= 300
    assert "SamplerCustomAdvanced" in cause
    assert "model.bin" in cause
    assert "Someone" not in cause
    assert "private folder" not in cause
    assert "do not show these words" not in cause
    assert "A separate private prompt" not in cause
    assert "traceback" not in cause


@pytest.mark.parametrize("remote", [False, True])
def test_execution_error_reaches_the_saved_job(client, settings, local_submit, monkeypatch, remote):
    connector = _service(settings, remote=remote)

    async def submit(_context):
        return SubmitResult(external_id="p1")

    async def prepared(*_args):
        pass

    monkeypatch.setattr(connector, "submit", submit)
    monkeypatch.setattr(connector, "preflight", prepared)
    original = client.app.state.registry.connector
    monkeypatch.setattr(client.app.state.registry, "connector", lambda connector_id:
                        connector if connector_id == "local_comfy" else original(connector_id))
    response = client.post("/api/jobs", json=local_submit)
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    for _ in range(100):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] == "failed":
            break
        time.sleep(0.01)
    assert job["state"] == "failed"
    assert job["error"]["code"] == "render_failed"
    assert "CLIPTextEncode: list index out of range" in job["error"]["message"]
    assert client.app.state.jobs.get(job_id).error_message == job["error"]["message"]
