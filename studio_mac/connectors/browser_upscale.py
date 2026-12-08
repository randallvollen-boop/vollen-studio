"""The on-device browser upscaler: a specification, not a service.

The upscale happens in the browser, on this device, with the WebSR model and
the WebGPU runtime this product ships. Nothing runs on the server, so
this connector has no submit, no poll, no fetch and no cancel: the browser
does the work and hands the finished picture back through the import route.

The connector exists so that the registry can publish what this Mac can do -
the upscaler is a real tool with a real state - and so that the settings
screen can show it next to the services that run elsewhere.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from studio_mac.config import Settings
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobInputRole,
    MediaType,
    Operation,
    PrivacyClass,
)
from studio_mac.registry import (
    CapabilitySpec,
    ConnectorSpec,
    EngineSpec,
    InputSlot,
    ModelSpec,
    SubmissionMode,
)


class BrowserUpscaleConnector:
    """The on-device browser upscaler."""

    def __init__(self, *, settings: Settings) -> None:
        self._settings = settings
        self._spec = _browser_spec()

    # -- the public state ---------------------------------------------------

    @property
    def spec(self) -> ConnectorSpec:
        return self._spec

    # -- the four methods a service would have ------------------------------

    async def submit(self, context: SubmitContext) -> SubmitResult:
        """There is no server-side run: the browser does the work."""

        raise _no_server_path()

    async def poll(self, external_id: str) -> PollResult:
        """There is no server-side run: the browser does the work."""

        raise _no_server_path()

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        """There is no server-side run: the browser does the work."""

        raise _no_server_path()

    async def cancel(self, external_id: str) -> None:
        """There is no server-side run: there is nothing to cancel."""

        raise _no_server_path()


def _no_server_path() -> StudioMacError:
    """The one refusal this connector gives."""

    return StudioMacError(
        "unsupported_capability",
        friendly_message("unsupported_capability"),
        status=422,
    )


def _browser_spec() -> ConnectorSpec:
    """The public state of the on-device upscaler."""

    return ConnectorSpec(
        id="browser_upscale",
        label="On-device browser upscale",
        kind=ConnectorKind.BROWSER,
        privacy_class=PrivacyClass.LOCAL_ONLY,
        capabilities=(
            CapabilitySpec(
                id="browser_upscale",
                media_type=MediaType.IMAGE,
                min_refs=1,
                max_refs=1,
                engines=(
                    EngineSpec(
                        id="balanced",
                        label="Balanced",
                        capabilities=frozenset({"browser_upscale"}),
                        sizes=(),
                        min_refs=1,
                        max_refs=1,
                        speed_lora_options=(),
                        default_speed_lora=None,
                    ),
                    EngineSpec(
                        id="best",
                        label="Best",
                        capabilities=frozenset({"browser_upscale"}),
                        sizes=(),
                        min_refs=1,
                        max_refs=1,
                        speed_lora_options=(),
                        default_speed_lora=None,
                    ),
                ),
                prompt_required=False,
                free=True,
            ),
            CapabilitySpec(
                id="upscale",
                media_type=MediaType.VIDEO,
                min_refs=1,
                max_refs=1,
                engines=(
                    EngineSpec(
                        id="balanced", label="Balanced", flavor="On this Mac",
                        capabilities=frozenset({"upscale"}), sizes=(), min_refs=1,
                        max_refs=1, speed_lora_options=(), default_speed_lora=None,
                    ),
                    EngineSpec(
                        id="best", label="Best", flavor="On this Mac",
                        capabilities=frozenset({"upscale"}), sizes=(), min_refs=1,
                        max_refs=1, speed_lora_options=(), default_speed_lora=None,
                    ),
                ),
                operation=Operation.UPSCALE,
                required_roles=frozenset({JobInputRole.SOURCE_VIDEO}),
                input_slots=(InputSlot(JobInputRole.SOURCE_VIDEO, required=True, max_count=1),),
                max_reference_videos=1,
                models=(
                    ModelSpec(id="websr/gan-s", engine_id="balanced"),
                    ModelSpec(id="websr/gan-m", engine_id="best"),
                ),
                submission_mode=SubmissionMode.SYNC,
                prompt_required=False,
                free=True,
            ),
        ),
        configured=True,
        enabled=True,
        key_present=False,
        concurrency=1,
        poll_timeout_s=1800.0,
        cost_hint="No API charge",
        latency_hint="A few minutes",
        health=ConnectorState.ACTIVE,
    )
