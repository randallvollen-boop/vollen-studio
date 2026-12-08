"""The tool routes: describing a picture and probing a connector."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Request

from studio_mac import host
from studio_mac.errors import (
    ERROR_STATUS,
    StudioMacError,
    friendly_message,
    sanitize_exception,
)
from studio_mac.logging_setup import get_logger
from studio_mac.models import (
    ConnectorPublic,
    DescribeRequest,
    DescribeResponse,
    JobState,
    JobSubmitRequest,
    MediaType,
    ReferenceInput,
)
from studio_mac.registry import ConnectorSpec, public_connector

LOGGER = get_logger("studio_mac.api.tools")

router = APIRouter()

#: The question the description service is asked.
DESCRIBE_PROMPT = "Describe this image faithfully for reuse as an image prompt."


def _description(result: dict[str, Any] | None) -> str:
    """The text of a finished description, wherever the connector put it."""

    if not result:
        return ""
    for key in ("description", "text", "caption"):
        value = result.get(key)
        if isinstance(value, str) and value.strip():
            return value
    for value in result.values():
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _describe_reference(app: Any, payload: DescribeRequest) -> ReferenceInput:
    """The picture the description is about.

    It is a picture of the gallery or a picture of one of the libraries:
    the screen asks for the same three sources everywhere, and this is
    the place where the one that was chosen becomes a reference.
    """

    if payload.artifact_job_id:
        if app.state.jobs.get(payload.artifact_job_id) is None:
            raise StudioMacError(
                "job_not_found", friendly_message("job_not_found"), status=404
            )
        artifacts = app.state.artifacts.list_for_job(payload.artifact_job_id)
        if not artifacts:
            raise StudioMacError(
                "artifact_not_found", friendly_message("artifact_not_found"), status=404
            )
        return ReferenceInput(job_id=payload.artifact_job_id)
    if payload.asset_id:
        if app.state.assets.get(payload.asset_id) is None:
            raise StudioMacError(
                "asset_not_found", friendly_message("asset_not_found"), status=404
            )
        return ReferenceInput(asset_id=payload.asset_id)
    raise StudioMacError(
        "invalid_request",
        "Choose a picture to describe.",
        status=400,
        field="artifact_job_id",
    )


@router.post("/api/describe", response_model=DescribeResponse)
async def describe(payload: DescribeRequest, request: Request) -> DescribeResponse:
    """Describe a picture with the service that is set up for it."""

    app = request.app
    registry = app.state.registry
    reference = _describe_reference(app, payload)
    eligible = registry.eligible(
        operation="describe",
        input_roles=("reference_image",),
        media_type=MediaType.IMAGE,
    )
    if not eligible:
        raise StudioMacError(
            "connector_not_configured",
            friendly_message("connector_not_configured"),
            status=409,
        )
    spec = eligible[0]
    submit = JobSubmitRequest(
        tool_id="describe",
        connector_id=spec.id,
        capability="describe",
        prompt=DESCRIBE_PROMPT,
        engine_id="describe",
        references=[reference],
        describe_direction=(payload.direction or "").strip() or None,
        offbox_consent=True,
    )
    runner = app.state.runner
    record = await runner.submit(submit)
    task = runner.task_for(record.job_id)
    if task is not None:
        try:
            await asyncio.wait_for(
                asyncio.shield(task), timeout=app.state.settings.poll_timeout_s
            )
        except asyncio.TimeoutError as exc:
            raise StudioMacError(
                "connector_timeout",
                friendly_message("connector_timeout"),
                status=504,
            ) from exc
        except Exception as exc:  # noqa: BLE001 - the job records its own failure
            LOGGER.error("describe failed: %s", sanitize_exception(exc))
    finished = app.state.jobs.get(record.job_id)
    if finished is None or finished.state is not JobState.COMPLETED:
        code = finished.error_code if finished is not None else "internal_error"
        if code not in ERROR_STATUS:
            code = "internal_error"
        raise StudioMacError(code, friendly_message(code), status=ERROR_STATUS[code])
    text = _description(finished.result)
    if not text:
        raise StudioMacError(
            "internal_error", "No description came back. Try again.", status=500
        )
    return DescribeResponse(description=text)


@router.post("/api/connectors/{connector_id}/probe", response_model=ConnectorPublic)
async def probe_connector(connector_id: str, request: Request) -> ConnectorPublic:
    """Check a service and publish its new state through the registry."""

    app = request.app
    registry = app.state.registry
    if not registry.has(connector_id):
        raise StudioMacError(
            "invalid_request",
            f"That service is not known on {host.device_phrase()}.",
            status=400,
            field="connector_id",
        )
    connector = registry.connector(connector_id)
    probe = getattr(connector, "probe", None)
    if callable(probe):
        try:
            outcome = await probe()
        except Exception as exc:  # noqa: BLE001 - a failed probe is a state, not a crash
            LOGGER.error("probe failed: %s", sanitize_exception(exc))
            outcome = None
        if isinstance(outcome, ConnectorSpec):
            registry.replace_spec(connector_id, outcome)
    return public_connector(registry.spec(connector_id))
