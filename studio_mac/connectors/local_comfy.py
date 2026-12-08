"""The picture service: ComfyUI, on this Mac or on another one.

The connector draws with the model families this Mac knows: Qwen-Image 2.1
(the one that has always been here), FLUX.2 Klein 4B and Krea 2. Every
family has its own workflow template and its own builders, and a request
says which engine it rides, so the graph is built from the template of
that family. The connector does not know any family by name: it reads the
family spec, and everything family-specific - the files, the nodes, the
sampling, the LoRA, the Advisor rules - is in there. A family whose files
are not on the ComfyUI machine is still published: it is shown as
unavailable, and it says that the files have to be installed there. A
family whose template is not here cannot be drawn at all, and it says that
it is not set up.

The connector owns the whole conversation with ComfyUI:

* the preflight - is the disk big enough, does ComfyUI carry the nodes the
  graph needs;
* the submit - the graph goes out, ComfyUI answers a prompt id;
* the poll - the history entry tells whether the render is done;
* the fetch - the finished picture comes back through ``/view`` and is
  written into the job's own folder as an ``.incoming-`` file;
* the finalize - ComfyUI's own copy of the picture is deleted once the
  runner has stored the job's artifacts.

ComfyUI may be on this Mac or somewhere else. When it is somewhere else
the address is the operator's own private network (a LAN address, a
Tailscale address, a private name), and the connector carries a token
with it when the other machine wants one. The token is never written
down, never logged and never published: only whether there is one.

The reference pictures are staged by the runner next to the job, named
``ref-1``, ``ref-2``, ``ref-3``. This connector uploads them to ComfyUI
(the ``input`` folder, in the ``studio-mac`` subfolder) and hands the names
ComfyUI answers with to the workflow builder.

The slot is NOT this connector's business: the runner keeps one local
lane, and a second picture waits for its turn instead of being refused.
"""

from __future__ import annotations

import asyncio
import dataclasses
import math
import re
import secrets
import shutil
import ssl
import time
from collections.abc import Mapping as MappingABC
from collections.abc import Sequence as SequenceABC
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlsplit

import httpx

from studio_mac import (
    clip_upscale,
    ffmpeg_tools,
    sizes,
    workflows_box,
    workflows_upscale,
)
from studio_mac.config import (
    DEFAULT_COMFY_AUTH_HEADER,
    LOOPBACK_HOSTS,
    Settings,
    pin_private_url,
)
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.errors import (
    StudioMacError,
    friendly_message,
    sanitize_exception,
    sanitize_text,
)
from studio_mac.families import (
    CAPABILITY_LIMITS,
    DEFAULT_FAMILY,
    BuildRequest,
    FamilyEngine,
    FamilySpec,
    comfy_folder,
    families,
    family_of,
    pose_megapixels_of,
    template_node_classes,
    tier_folders,
)
from studio_mac.logging_setup import get_logger
from studio_mac.loras import (
    LORA_SUBFOLDER,
    ResolvedLora,
    clamp_strength,
    loras_of_request,
)
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobInputRole,
    JobState,
    JobSubmitRequest,
    MediaType,
    Operation,
    PrivacyClass,
)
from studio_mac.registry import (
    COMFY_CONNECTOR_ID,
    CapabilitySpec,
    ConnectorSpec,
    EngineSpec,
    InputSlot,
    ModelSpec,
    SizeSpec,
)
from studio_mac.model_profiles import (
    ModelProfile,
    apply_profile,
    profile_by_id,
)
from studio_mac.workflows import sampler_steps

LOGGER = get_logger("studio_mac.connectors.local_comfy")

#: The sizes the Turbo engine has proven on this Mac.
# The order is the order the screen offers them: portrait first is the default.
TURBO_SIZES: tuple[tuple[int, int], ...] = ((832, 1216), (1024, 1024), (1216, 832))
assert set(TURBO_SIZES) == sizes.PROVEN_SIZES

#: The size a request without one gets.
DEFAULT_SIZE = (1024, 1024)

#: The subfolder the reference pictures are uploaded into.
INPUT_SUBFOLDER = "studio-mac"

#: The timeouts of a small request: a probe may not hang.
PROBE_TIMEOUT = httpx.Timeout(connect=5.0, read=10.0, write=10.0, pool=5.0)

#: The timeouts of a big one: an upload or a finished picture may take
#: its time, but not forever.
PAYLOAD_TIMEOUT = httpx.Timeout(connect=10.0, read=120.0, write=120.0, pool=10.0)

#: The timeout of a poll: the machine may be busy with a render, and the
#: answer may take a moment.
POLL_TIMEOUT = httpx.Timeout(connect=5.0, read=30.0, write=10.0, pool=5.0)

#: How many polls in a row may fail before the render is called off. A
#: short outage is survived; a machine that is gone is not waited for
#: until the deadline.
MAX_POLL_FAILURES = 5
CANCEL_CONFIRM_S = 10.0
CANCEL_CONFIRM_STEP_S = 0.5
#: A render missing from ComfyUI's history and queue is called lost after
#: this many checks in a row, this many seconds apart.
LOST_CHECKS = 3
LOST_CHECK_S = 15.0

#: How long the answer of ComfyUI about its files and its nodes is kept.
SNAPSHOT_TTL_S = 300.0

#: How long the whole snapshot may take. A machine that is slow, or gone,
#: must not hold the settings screen: the rest of the answer is unknown
#: and the screen says so.
SNAPSHOT_BUDGET_S = 12.0

#: The mime type of a staged reference, by its file name.
_MIME_BY_SUFFIX = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".wav": "audio/wav",
    ".flac": "audio/flac",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
}

#: The capability of the picture upscaler. It is not the ``upscale`` of
#: the studio: that one makes a CLIP bigger.
UPSCALE_CAPABILITY = "image_upscale"

#: How long ComfyUI may take over one chunk of a clip before it is given up.
CLIP_CHUNK_TIMEOUT_S = 1800.0

#: How long the studio waits between two looks at the history of ComfyUI.
RUN_WAIT_STEP_S = 3.0

#: How long ffmpeg may take over one call of the clip upscale.
CLIP_FFMPEG_TIMEOUT_S = ffmpeg_tools.FFMPEG_TIMEOUT_S

#: The folder ComfyUI keeps the files of the upscale models in.
UPSCALE_MODEL_FOLDER = "upscale_models"

#: The node of ComfyUI that names the files of the upscale folder.
UPSCALE_LOADER_NODE = "UpscaleModelLoader"

#: The key of the recipe that names the graph's final output nodes.
OUTPUT_NODES_KEY = "output_nodes"


@dataclass(frozen=True, slots=True)
class ComfyOutput:
    """One picture or video ComfyUI wrote."""

    filename: str
    subfolder: str = ""
    type: str = "output"


@dataclass(frozen=True, slots=True)
class _Answer:
    """What ComfyUI answered: the document, and the status it came with.

    A status of zero means the answer never came: the machine did not
    answer at all.
    """

    document: dict[str, Any] | None = None
    status: int = 0


@dataclass(frozen=True, slots=True)
class GpuFacts:
    """The device ComfyUI draws with, as ComfyUI itself reported it.

    A fact that ComfyUI did not report is None: it is never guessed.
    """

    name: str | None = None
    vram_total_bytes: int | None = None
    vram_free_bytes: int | None = None


def _gpu_of(document: Any) -> GpuFacts:
    """The device of a /system_stats answer, or the facts that are empty."""

    if not isinstance(document, MappingABC):
        return GpuFacts()
    devices = document.get("devices")
    if not isinstance(devices, SequenceABC) or isinstance(devices, (str, bytes)):
        return GpuFacts()
    for device in devices:
        if not isinstance(device, MappingABC):
            continue
        name = device.get("name")
        total = device.get("vram_total")
        free = device.get("vram_free")
        return GpuFacts(
            name=str(name) if name else None,
            vram_total_bytes=int(total) if isinstance(total, (int, float)) else None,
            vram_free_bytes=int(free) if isinstance(free, (int, float)) else None,
        )
    return GpuFacts()


def _version_of(document: Any) -> str | None:
    """The version of ComfyUI in a /system_stats answer, or None.

    ComfyUI publishes its version beside the system facts. A service
    that does not answer, or that answers without a version, reports
    none: the studio says then that the version is not known.
    """

    if not isinstance(document, MappingABC):
        return None
    system = document.get("system")
    if not isinstance(system, MappingABC):
        return None
    version = system.get("comfyui_version")
    if isinstance(version, str) and version.strip():
        return version.strip()
    return None


class LocalComfyConnector:
    """One ComfyUI picture service, local or remote."""

    def __init__(
        self,
        *,
        settings: Settings,
        client: httpx.AsyncClient,
        workflow_template: Mapping[str, Any] | None = None,
        workflow_templates: Mapping[str, Mapping[str, Any]] | None = None,
        preferences_provider: Callable[[], Any] | None = None,
        lora_lookup: Callable[[str], Any] | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        # The operator's own settings: they say how many pictures an edit
        # may carry and how big a pose picture is read.
        self._preferences_provider = preferences_provider
        # The operator's own LoRAs: the row that says which file it is.
        self._lora_lookup = lora_lookup
        # The one model this Mac runs: the template is pointed at its files.
        self._profile = profile_by_id(settings.model_profile)
        # The template of every family this Mac has.
        self._templates = _templates_of(
            workflow_template, workflow_templates, self._profile
        )
        self._base = settings.comfy_base_url.rstrip("/")
        # Whether ComfyUI is somewhere else than this Mac. A ComfyUI
        # somewhere else may be shared, and its folders are not ours.
        self._remote = bool(settings.comfy_is_remote)
        # The header the token is sent in, and the token itself. The
        # token is never written down and never logged.
        self._auth_header = str(
            settings.comfy_auth_header or DEFAULT_COMFY_AUTH_HEADER
        )
        token = settings.comfy_auth_token
        self._token = token.get_secret_value() if token is not None else ""
        # Which families have their files on the ComfyUI machine: True,
        # False, or None when ComfyUI could not answer.
        self._installed: dict[str, bool | None] = {}
        # The files ComfyUI holds, by folder, as they were last asked for.
        self._model_files: dict[str, list[str] | None] = {}
        # When the files were last asked for, and when the node classes
        # were last asked for. The settings screen must not wait for a
        # slow machine every time it opens.
        self._installed_at: float | None = None
        self._nodes: set[str] | None = None
        self._nodes_at: float | None = None
        # How many polls in a row failed, by prompt id.
        self._poll_failures: dict[str, int] = {}
        self._lost_checks: dict[str, tuple[float, int]] = {}
        # What each render was made with, by the prompt id ComfyUI gave it.
        self._recipes: dict[str, dict[str, Any]] = {}
        # The pictures ComfyUI wrote for a render, by the prompt id. They are
        # deleted once the job has stored its own copy.
        self._pending_outputs: dict[str, list[ComfyOutput]] = {}
        #: The finished clips of the clip upscale, by job id, and what each
        #: one made. The clip is made inside submit: there is nothing to
        #: wait for afterwards.
        self._clip_outputs: dict[str, Path] = {}
        self._clip_results: dict[str, dict[str, Any]] = {}
        #: What this studio uploaded to ComfyUI's input folder, by job id,
        #: as ComfyUI named it ("studio-mac/<name>"). Only these names are
        #: ever deleted again, and only on this Mac.
        self._uploads: dict[str, list[str]] = {}
        # The device ComfyUI draws with, as it last reported it.
        self._gpu: GpuFacts | None = None
        # The version of ComfyUI, as it last reported it. None when it
        # has not said, or when it does not say one.
        self._version: str | None = None

    # -- the requests -------------------------------------------------------

    def _auth_headers(self, header: str = "", token: str = "", *, use_saved: bool = True) -> dict[str, str]:
        """The header the token is sent in, when there is a token.

        No token means no header at all: a ComfyUI on this Mac is asked
        exactly as it was asked before.
        """

        name = header or self._auth_header or DEFAULT_COMFY_AUTH_HEADER
        secret = token or (self._token if use_saved else "")
        if not secret:
            return {}
        if name.strip().lower() == "authorization":
            return {name: f"Bearer {secret}"}
        return {name: secret}

    async def _request(
        self,
        method: str,
        path: str,
        *,
        base: str | None = None,
        auth_header: str = "",
        token: str = "",
        use_saved_token: bool = True,
        timeout: httpx.Timeout = PROBE_TIMEOUT,
        **kwargs: Any,
    ) -> httpx.Response:
        """One request to ComfyUI, with the token and the timeouts.

        The client never follows a redirect: a redirect would carry the
        token to a place the operator did not name.
        """

        headers = dict(kwargs.pop("headers", None) or {})
        headers.update(self._auth_headers(auth_header, token, use_saved=use_saved_token))
        original = f"{base or self._base}{path}"
        pinned, host_header, sni = pin_private_url(original)
        if pinned != original:
            headers["Host"] = host_header
            extensions = dict(kwargs.pop("extensions", None) or {})
            if sni:
                extensions["sni_hostname"] = sni
            kwargs["extensions"] = extensions
        return await self._client.request(
            method,
            pinned,
            headers=headers,
            timeout=timeout,
            follow_redirects=False,
            **kwargs,
        )

    @staticmethod
    def _unreachable() -> StudioMacError:
        """The refusal a request that never came back carries."""

        return StudioMacError(
            "comfyui_unreachable",
            friendly_message("comfyui_unreachable"),
            status=503,
        )

    @staticmethod
    def _refused(response: httpx.Response) -> StudioMacError:
        """The refusal an answer of ComfyUI carries."""

        if response.status_code in (401, 403):
            return StudioMacError(
                "comfyui_unauthorized",
                friendly_message("comfyui_unauthorized"),
                status=502,
            )
        return StudioMacError(
            "comfyui_unavailable",
            friendly_message("comfyui_unavailable"),
            status=503,
        )

    @staticmethod
    def _bad_answer() -> StudioMacError:
        """The refusal an answer that is not the one we asked for carries."""

        return StudioMacError(
            "connector_bad_response",
            friendly_message("connector_bad_response"),
            status=502,
        )

    # -- the public state ---------------------------------------------------

    @property
    def spec(self) -> ConnectorSpec:
        """The public state of the service, as it is right now.

        It is built on every access: the model files of this Mac may
        change while the product runs, and the state says what is there.
        """

        return _local_spec(
            self._settings,
            self._installed,
            self._templates,
            self._model_files,
        )

    def _preferences(self) -> Any | None:
        """The operator's own settings, or None when they cannot be read."""

        provider = self._preferences_provider
        if provider is None:
            return None
        try:
            return provider()
        except Exception as exc:  # noqa: BLE001 - a missing setting must not stop a render
            LOGGER.error(
                "the preferences could not be read: %s", sanitize_exception(exc)
            )
            return None

    # -- the preflight ------------------------------------------------------

    async def preflight(self, request: JobSubmitRequest) -> None:
        """Refuse a render this Mac cannot make.

        Two things are checked: the free disk space (the render is refused
        below 8 GiB) and the nodes ComfyUI carries (the graph needs them).
        """

        free = _free_bytes(self._settings.data_root)
        if free < self._settings.render_min_free_bytes:
            raise StudioMacError(
                "low_disk", friendly_message("low_disk"), status=507
            )
        available = await self._node_classes()
        if available is None:
            raise StudioMacError(
                "comfyui_unreachable",
                friendly_message("comfyui_unreachable"),
                status=503,
            )
        missing = self._missing_nodes(request, available)
        if missing:
            raise StudioMacError(
                "comfyui_missing_nodes",
                friendly_message("comfyui_missing_nodes"),
                status=503,
                field="nodes",
            )

    def _missing_nodes(
        self, request: JobSubmitRequest, available: set[str]
    ) -> list[str]:
        """The node classes the request's graph needs and ComfyUI lacks."""

        if self._is_clip_upscale(request):
            return [
                name for name in workflows_upscale.CLIP_NODE_CLASSES
                if name not in available
            ]
        if self._is_image_upscale(request):
            return [
                name for name in workflows_upscale.UPSCALE_NODE_CLASSES
                if name not in available
            ]
        family = self._family_of(request)
        required = self._required_nodes(request, family)
        missing = [name for name in required if name not in available]
        sampler = family.sampler_nodes
        if not sampler:
            # The family carries its own sampler: the template says so.
            return missing
        if any(name in available for name in sampler):
            return missing
        if any(name in required for name in sampler):
            return missing
        missing.append(" or ".join(sampler))
        return missing

    def _required_nodes(
        self, request: JobSubmitRequest, family: FamilySpec
    ) -> tuple[str, ...]:
        """The node classes the request's graph will need.

        They are the classes of the template of the family, unless the
        family says otherwise, plus the ones an edit adds.
        """

        template = self._templates.get(family.id)
        if family.node_classes is not None:
            names = list(family.node_classes)
        else:
            names = list(template_node_classes(template))
        if self._is_edit(request):
            names.extend(family.edit_nodes)
            if str(request.edit_size or "match") == "match" and family.match_size_node:
                names.append(family.match_size_node)
        if self._uses_speed_schedule(request, family):
            names.extend(family.speed_lora_nodes)
        return tuple(names)

    def _family_of(self, request: JobSubmitRequest) -> FamilySpec:
        """The family the request rides."""

        return family_of(request.engine_id, fallback=DEFAULT_FAMILY)

    def _is_edit(self, request: JobSubmitRequest) -> bool:
        """Whether the request draws with reference pictures."""

        return request.capability == "edit" or (
            request.capability == "t2i" and bool(request.references)
        )

    def _uses_speed_schedule(
        self, request: JobSubmitRequest, family: FamilySpec
    ) -> bool:
        """Whether the graph will carry the fixed schedule of the family.

        The schedule is the one of a family that has a speed LoRA: a
        picture from words rides it, and an edit does not.
        """

        if not family.speed_lora_nodes:
            return False
        if request.capability == "edit":
            return False
        if request.capability == "t2i" and request.references:
            # A text-to-picture request with a source picture runs as a
            # one-picture edit, and that graph keeps the plain sampler.
            return False
        return self._effective_speed_lora(request)

    async def _run_and_wait(
        self,
        graph: Mapping[str, Any],
        timeout: float,
        stopped: Any = None,
        *,
        request: JobSubmitRequest,
        error_message: str = "",
    ) -> dict[str, Any]:
        """Queue one graph and wait for its outputs.

        A cancel or a timeout takes the graph off the machine again. The
        words of the failure are the ones of the step: a step that
        describes a person says so, and a step that looks through a clip
        says that instead.
        """

        prompt_id = await self._queue_prompt(graph, request)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if stopped is not None and stopped():
                await self._cancel_remote(prompt_id)
                _check_stopped(stopped)
            await asyncio.sleep(RUN_WAIT_STEP_S)
            try:
                response = await self._request(
                    "GET", f"/history/{prompt_id}", timeout=POLL_TIMEOUT
                )
                entry = response.json().get(prompt_id) if response.status_code == 200 else None
            except (httpx.HTTPError, ValueError, AttributeError):
                continue
            if not isinstance(entry, dict):
                continue
            status = entry.get("status") if isinstance(entry.get("status"), dict) else {}
            if str(status.get("status_str") or "") == "error":
                break
            outputs = entry.get("outputs")
            if status.get("completed") and isinstance(outputs, dict):
                return outputs
        await self._cancel_remote(prompt_id)
        raise StudioMacError(
            "internal_error",
            error_message or "ComfyUI could not finish that job. Try again.",
            status=500,
        )

    # -- the graph ----------------------------------------------------------

    @staticmethod
    def _is_image_upscale(request: JobSubmitRequest) -> bool:
        """Whether a request is a picture upscale.

        It is not the ``upscale`` of the studio: that one makes a CLIP
        bigger. This one makes a picture bigger.
        """

        return str(request.capability) == UPSCALE_CAPABILITY

    @staticmethod
    def _is_clip_upscale(request: JobSubmitRequest) -> bool:
        """Whether a request is the upscale of a clip (the ``upscale``)."""

        return str(request.capability) == Operation.UPSCALE.value

    async def _node_classes(self, *, force: bool = False) -> set[str] | None:
        """The node classes ComfyUI carries, or None when it cannot answer.

        The answer is kept for a while: a remote machine may be slow, and
        the settings screen must not wait for it every time it opens. A
        machine that refuses the token says so at once.
        """

        if not force and self._nodes is not None and _fresh(self._nodes_at):
            return self._nodes
        answer = await self._object_info()
        if answer.status in (401, 403):
            raise StudioMacError(
                "comfyui_unauthorized",
                friendly_message("comfyui_unauthorized"),
                status=502,
            )
        if answer.status == 200 and answer.document is None:
            # Something answered, but it did not answer like ComfyUI.
            raise StudioMacError(
                "comfyui_incompatible",
                friendly_message("comfyui_incompatible"),
                status=502,
            )
        if answer.document is None:
            return None
        self._nodes = {str(name) for name in answer.document}
        self._nodes_at = time.monotonic()
        return self._nodes

    async def _object_info(
        self,
        *,
        base: str | None = None,
        auth_header: str = "",
        token: str = "",
        use_saved_token: bool = True,
    ) -> _Answer:
        """What ComfyUI says about its nodes."""

        try:
            response = await self._request(
                "GET",
                "/object_info",
                base=base,
                auth_header=auth_header,
                token=token,
                use_saved_token=use_saved_token,
            )
        except httpx.HTTPError as exc:
            LOGGER.error("comfy node list failed: %s", sanitize_exception(exc))
            return _Answer()
        if response.status_code != 200:
            return _Answer(status=response.status_code)
        try:
            document = response.json()
        except ValueError:
            return _Answer(status=response.status_code)
        if not isinstance(document, dict):
            return _Answer(status=response.status_code)
        return _Answer(document=document, status=response.status_code)

    def build_workflow(
        self,
        request: JobSubmitRequest,
        *,
        reference_images: Sequence[str] | None = None,
        filename_prefix: str | None = None,
        loras: Sequence[ResolvedLora] | None = None,
    ) -> tuple[dict[str, Any], str]:
        """The graph for one request, and the id of its save node.

        ``reference_images`` are the names ComfyUI gave the uploaded
        reference pictures, and ``filename_prefix`` is where the finished
        picture is written. Both default to the values a plain text-to-picture
        request needs, so the one-argument call still builds a graph.

        ``loras`` are the LoRAs of the request, already resolved. They are
        left out when the caller has not resolved them: the LoRAs of this
        Mac are then found in the library of this Mac.

        The model behind the engine says how many pictures the graph may
        carry: the limit of the operator was enforced when the job was
        taken, and a job that waits in the queue keeps the pictures it
        was given. The pose picture is read the way the job asked for:
        the size is stored with the job, and a job that carries none was
        made before the setting existed, so the setting of the moment
        is used.

        The family of the engine says which graph is built: the connector
        does not know any family by name.
        """

        prefix = filename_prefix or "studio-mac/image"
        seed = self._seed(request)
        prefs = self._preferences()
        # The model behind the engine says how many pictures the graph may
        # carry: the family of the engine, and not the limit of the
        # operator, which was enforced when the job was taken.
        family = self._family_of(request)
        template = self._templates.get(family.id)
        if template is None:
            raise StudioMacError(
                "invalid_request",
                "That request cannot be turned into a render.",
                status=400,
            )
        max_references = family.max_refs
        pose_megapixels = self._pose_megapixels(request, prefs)
        resolved = list(loras) if loras is not None else self._loras_for(request)
        editing = self._is_edit(request)
        builder = family.builders.edit if editing else family.builders.t2i
        if builder is None:
            raise StudioMacError(
                "invalid_request",
                "That request cannot be turned into a render.",
                status=400,
            )
        references: list[str] = []
        if editing:
            references = [str(name) for name in (reference_images or []) if name]
            if not references:
                raise StudioMacError(
                    "reference_count",
                    friendly_message("reference_count"),
                    status=422,
                    field="references",
                )
            width, height = request.width, request.height
        else:
            width, height = self._size(request)
        build_request = BuildRequest(
            prompt=request.prompt,
            seed=seed,
            filename_prefix=prefix,
            width=width,
            height=height,
            edit_size=str(request.edit_size or "match"),
            reference_images=tuple(references),
            max_references=max_references,
            pose_megapixels=pose_megapixels,
            speed_lora=self._effective_speed_lora(request),
            profile=self._profile,
            lead_loras=self._lead_loras(request),
        )
        try:
            graph, save_id = builder(template, build_request)
        except ValueError as exc:
            raise StudioMacError(
                "invalid_request",
                "That request cannot be turned into a render.",
                status=400,
            ) from exc
        self._apply_loras(graph, resolved, family)
        return graph, save_id

    async def resolve_loras(self, request: JobSubmitRequest) -> list[ResolvedLora]:
        """The LoRAs of a request, ready for the graph.

        The LoRAs of this Mac come from the library of this Mac.
        """

        entries = loras_of_request(request)
        if not entries:
            return []
        family = family_of(request.engine_id)
        resolved: list[ResolvedLora] = []
        for entry in entries:
            lora_id = str(entry["lora_id"])
            resolved.append(self._our_lora(lora_id, entry.get("strength"), family))
        return resolved

    def _loras_for(self, request: JobSubmitRequest) -> list[ResolvedLora]:
        """The LoRAs of a request that are the operator's own.

        The list is empty when the request names no LoRA. A LoRA of
        another family is refused: it would not fit the model the engine
        draws with.
        """

        entries = loras_of_request(request)
        if not entries:
            return []
        family = family_of(request.engine_id)
        found: list[ResolvedLora] = []
        for entry in entries:
            lora_id = str(entry["lora_id"])
            found.append(self._our_lora(lora_id, entry.get("strength"), family))
        return found

    def _our_lora(
        self, lora_id: str, strength: Any, family: FamilySpec | None
    ) -> ResolvedLora:
        """One LoRA of the library of this Mac, and how hard it pushes."""

        lookup = self._lora_lookup
        if lookup is None:
            raise StudioMacError(
                "invalid_request",
                "That request cannot be turned into a render.",
                status=400,
                field="lora_id",
            )
        record = lookup(lora_id)
        if record is None:
            raise StudioMacError(
                "lora_not_found", friendly_message("lora_not_found"), status=404,
                field="lora_id",
            )
        if family is None or str(record.family_id) != family.id:
            raise StudioMacError(
                "invalid_request",
                "That LoRA does not fit this engine.",
                status=400,
                field="lora_id",
            )
        value = strength
        if value is None:
            value = getattr(record, "default_strength", None)
        return ResolvedLora(
            comfy_name=str(record.comfy_name),
            strength=clamp_strength(value),
            label=str(getattr(record, "name", "") or "").strip() or None,
            family_id=str(record.family_id),
        )

    def _lead_loras(self, request: JobSubmitRequest) -> tuple[tuple[str, float], ...]:
        """The LoRAs of the tools of a request: the file and how hard it
        pushes.

        These ride in front of the speed LoRA of the model. They are not
        the LoRAs of the operator, and they are not part of the recipe:
        the recipe says what the operator chose.
        """

        entries = getattr(request, "lead_loras", None) or []
        found: list[tuple[str, float]] = []
        for entry in entries:
            name = str(getattr(entry, "name", "") or "").strip()
            if not name:
                continue
            try:
                strength = float(getattr(entry, "strength", 1.0))
            except (TypeError, ValueError):
                strength = 1.0
            found.append((name, strength))
        return tuple(found)

    def _apply_loras(
        self,
        graph: dict[str, Any],
        loras: Sequence[ResolvedLora],
        family: FamilySpec,
    ) -> None:
        """Put the LoRAs into the graph, one chain per LoRA.

        The LoRAs of this Mac ride the same chain, in the order they were
        chosen: the graph of a family does not know where a file came from.
        """

        if not loras:
            return
        applier = family.apply_loras
        if applier is None:
            raise StudioMacError(
                "invalid_request",
                "That request cannot be turned into a render.",
                status=400,
                field="lora_id",
            )
        entries: list[tuple[str, float]] = []
        for lora in loras:
            name = str(lora.comfy_name or "")
            if not name:
                raise StudioMacError(
                    "invalid_request",
                    "That request cannot be turned into a render.",
                    status=400,
                    field="lora_id",
                )
            entries.append((name, float(lora.strength)))
        try:
            applier(graph, loras=entries)
        except ValueError as exc:
            raise StudioMacError(
                "invalid_request",
                "That request cannot be turned into a render.",
                status=400,
                field="lora_id",
            ) from exc

    def _seed(self, request: JobSubmitRequest) -> int:
        """The seed of the render: the one asked for, or a fresh one."""

        if request.seed is None:
            return secrets.randbelow(4294967296)
        return int(request.seed)

    def _pose_megapixels(
        self, request: JobSubmitRequest, prefs: Any | None
    ) -> float | None:
        """How big a pose picture of this job is read.

        The job carries the size it was made with, so that a render that
        waits in the queue is read the way it was asked for. A job that
        carries none was made before the setting existed: the setting of
        the moment is used for it.
        """

        if "pose_megapixels" in request.model_fields_set:
            value = request.pose_megapixels
            return None if value is None else float(value)
        return pose_megapixels_of(prefs)

    def _size(self, request: JobSubmitRequest) -> tuple[int, int]:
        """The size of the render."""

        if request.width is not None and request.height is not None:
            return int(request.width), int(request.height)
        return DEFAULT_SIZE

    def _effective_speed_lora(self, request: JobSubmitRequest) -> bool:
        """Whether the speed LoRA can ride on the connected machine.

        A machine that is not this one holds no speed LoRA of the Mac. When the
        selected profile names one and the file list of the machine does
        not, the graph uses that profile's standard sampling instead.
        """

        return effective_speed_lora(
            {"speed_lora": request.speed_lora, "engine_id": request.engine_id},
            remote=self._remote,
            profile=self._profile,
            model_files=self._model_files,
        )

    # -- the submit ---------------------------------------------------------

    def build_upscale_workflow(
        self,
        request: JobSubmitRequest,
        *,
        uploaded: Mapping[JobInputRole, Sequence[str]] | None = None,
        filename_prefix: str = "studio-mac/upscale",
    ) -> tuple[dict[str, Any], str]:
        """The Real-ESRGAN graph for one bigger picture.

        One picture goes in and one picture comes back, bigger. The
        engine says how much bigger it is: the file of the engine has to
        be on the machine that makes it.
        """

        names = dict(uploaded or {})
        pictures = list(names.get(JobInputRole.REFERENCE_IMAGE, ()))
        pictures += list(names.get(JobInputRole.REFERENCE_IMAGES, ()))
        if len(pictures) != 1:
            raise StudioMacError(
                "reference_count",
                friendly_message("reference_count"),
                status=422,
                field="inputs",
            )
        engine_id = str(request.engine_id)
        if engine_id not in workflows_upscale.ENGINE_FILES:
            raise StudioMacError(
                "invalid_request",
                "That upscale engine is not one of this studio's.",
                status=422,
                field="engine_id",
                public=True,
            )
        try:
            graph, save_ids = workflows_upscale.build_upscale_workflow(
                pictures[0], engine_id, filename_prefix
            )
        except ValueError as exc:
            raise StudioMacError(
                "invalid_request",
                "That request cannot be turned into a render.",
                status=400,
            ) from exc
        return graph, save_ids[0]

    def _guard_upscale_size(
        self, request: JobSubmitRequest, context: SubmitContext
    ) -> None:
        """Refuse a picture that would come out too big to open.

        The size of the picture is read from the file the runner staged.
        A picture whose size cannot be read is let through: the render
        may still be small enough, and a missing file is not a fault of
        the operator.
        """

        engine_id = str(request.engine_id)
        if engine_id not in workflows_upscale.ENGINE_SCALE:
            return
        path = _upscale_source(context)
        if path is None:
            return
        from PIL import Image

        try:
            with Image.open(path) as picture:
                width, height = picture.size
        except Exception:  # noqa: BLE001 - a picture this Mac cannot read
            return
        if not workflows_upscale.too_big(width, height, engine_id):
            return
        raise StudioMacError(
            "invalid_size",
            "That picture would come out too big to open. Make it smaller first.",
            status=422,
            field="inputs",
            public=True,
        )

    # -- the upscale of a clip ----------------------------------------------

    async def _submit_clip_upscale(self, context: SubmitContext) -> SubmitResult:
        """Make a clip bigger, one short chunk at a time.

        The clip is probed, refused when it is too long or would come out
        too big, cut into video-only chunks of an exact number of frames,
        and every chunk goes through ComfyUI on its own: the frames of the
        chunk that is in ComfyUI are the only ones in its memory. The
        bigger chunks are joined, and the sound of the original clip is
        put back. The work happens here, before the job is handed on: the
        poll and the fetch only hand over the file.
        """

        request = context.request
        engine_id = str(request.engine_id)
        if engine_id not in workflows_upscale.ENGINE_SCALE:
            raise StudioMacError(
                "invalid_request",
                "That upscale engine is not one of this studio's.",
                status=422,
                field="engine_id",
                public=True,
            )
        clips = [
            item for item in context.inputs if item.role is JobInputRole.SOURCE_VIDEO
        ]
        if len(clips) != 1:
            raise StudioMacError(
                "invalid_request",
                "Making a clip bigger takes one clip.",
                status=422,
                field="inputs",
                public=True,
            )
        root = Path(context.artifact_dir)
        root.mkdir(parents=True, exist_ok=True)
        try:
            source = ffmpeg_tools.inside_root(root, Path(clips[0].path))
        except ValueError:
            raise StudioMacError(
                "invalid_request",
                "That clip is not part of this job.",
                status=422,
                field="inputs",
                public=True,
            ) from None
        binary = ffmpeg_tools.ffmpeg_binary()
        if not binary:
            raise _clip_failed()
        facts = await ffmpeg_tools.probe_video(source)
        if (
            facts is None
            or not facts.has_video
            or not facts.width
            or not facts.height
            or facts.fps is None
        ):
            raise _clip_failed()
        fps = facts.fps
        rate = fps[0] / fps[1]
        total = facts.frame_count or int(round((facts.duration_ms or 0) / 1000.0 * rate))
        seconds = (facts.duration_ms or 0) / 1000.0 or (total / rate)
        if total < 1:
            raise _clip_failed()
        # Refused before any work: nothing is cut, uploaded or queued.
        if workflows_upscale.clip_too_long(seconds):
            raise StudioMacError(
                "invalid_size",
                f"That clip is longer than {workflows_upscale.MAX_CLIP_SECONDS} "
                "seconds. Trim it first.",
                status=422,
                field="inputs",
                public=True,
            )
        if workflows_upscale.too_big(facts.width, facts.height, engine_id):
            raise StudioMacError(
                "invalid_size",
                "That clip would come out too big to open. Make it smaller first.",
                status=422,
                field="inputs",
                public=True,
            )
        frames = workflows_upscale.chunk_frames(facts.width, facts.height, rate, engine_id)
        work = root / f".clipup-{context.job_id}"
        target = root / "upscaled.mp4"
        stopped = context.cancelled
        running: dict[str, Any] = {"process": None}

        def remember(process: Any) -> None:
            running["process"] = process

        async def stop_when_cancelled() -> None:
            while not (stopped is not None and stopped()):
                await asyncio.sleep(0.05)
            process = running.get("process")
            if process is not None:
                try:
                    process.terminate()
                except (ProcessLookupError, OSError):
                    pass

        async def ffmpeg(arguments: list[str]) -> int:
            try:
                return await ffmpeg_tools.run_ffmpeg(
                    arguments, timeout_s=CLIP_FFMPEG_TIMEOUT_S, process_started=remember
                )
            finally:
                running["process"] = None
                _check_stopped(stopped)

        watcher = asyncio.create_task(stop_when_cancelled())
        try:
            work.mkdir(parents=True, exist_ok=True)
            try:
                split = clip_upscale.split_arguments(
                    binary, source, work, frames=frames, total_frames=total,
                    fps=fps, root=root,
                )
            except ValueError:
                raise _clip_failed() from None
            if await ffmpeg(split) != 0:
                raise _clip_failed()
            chunks = sorted(work.glob(clip_upscale.CHUNK_GLOB))
            if not chunks:
                raise _clip_failed()
            bigger: list[Path] = []
            took: list[float] = []
            report = getattr(context, "report_progress", None)
            for number, chunk in enumerate(chunks, start=1):
                _check_stopped(stopped)
                if callable(report):
                    report(clip_upscale.progress_words(number, len(chunks), took))
                began = time.monotonic()
                bigger.append(
                    await self._upscale_chunk(context, chunk, work, number, engine_id)
                )
                took.append(time.monotonic() - began)
            listing = work / "list.txt"
            try:
                listing.write_text(
                    "\n".join(clip_upscale.join_list(bigger, listing, root=root)) + "\n",
                    encoding="utf-8",
                )
                joined = work / "joined.mp4"
                join = clip_upscale.join_arguments(binary, listing, joined, root=root)
            except ValueError:
                raise _clip_failed() from None
            if await ffmpeg(join) != 0:
                raise _clip_failed()
            if target.exists():
                target.unlink()
            if facts.has_audio:
                code = await ffmpeg(
                    clip_upscale.mux_arguments(binary, joined, source, target, root=root)
                )
                if code != 0:
                    # A sound an mp4 cannot hold as it is is made AAC.
                    code = await ffmpeg(
                        clip_upscale.mux_arguments(
                            binary, joined, source, target, root=root,
                            reencode_sound=True,
                        )
                    )
                if code != 0:
                    raise _clip_failed()
            else:
                shutil.move(str(joined), str(target))
        except BaseException:
            if target.exists():
                try:
                    target.unlink()
                except OSError:
                    pass
            raise
        finally:
            watcher.cancel()
            shutil.rmtree(work, ignore_errors=True)
        self._clip_outputs[context.job_id] = target
        self._clip_results[context.job_id] = {
            "operation": Operation.UPSCALE.value,
            "engine_id": engine_id,
            "scale": workflows_upscale.ENGINE_SCALE[engine_id],
            "chunks": len(chunks),
            "frames": total,
        }
        return SubmitResult(external_id=context.job_id)

    async def _upscale_chunk(
        self,
        context: SubmitContext,
        chunk: Path,
        work: Path,
        number: int,
        engine_id: str,
    ) -> Path:
        """One chunk through ComfyUI: up, queued, waited for, taken back.

        ComfyUI's copy of the answer is deleted as soon as it is taken, so
        a long clip does not fill the output folder of the machine.
        """

        stopped = context.cancelled
        name = await self._upload_reference(
            chunk, upload_name=f"{context.job_id}-{chunk.name}"
        )
        self._remember_upload(context.job_id, name)
        try:
            return await self._upscale_uploaded_chunk(
                context, work, number, engine_id, name
            )
        finally:
            # This chunk is done, whatever way: its upload goes now, so a
            # long clip never piles its chunks up in ComfyUI's input folder.
            self._forget_upload(context.job_id, name)

    async def _upscale_uploaded_chunk(
        self,
        context: SubmitContext,
        work: Path,
        number: int,
        engine_id: str,
        name: str,
    ) -> Path:
        """The queued, waited for and taken back part of one chunk."""

        stopped = context.cancelled
        graph, save_id = workflows_upscale.build_clip_upscale_workflow(
            name, engine_id, f"studio-mac/{context.job_id}/clip-{number:04d}"
        )
        outputs = await self._run_and_wait(
            graph,
            CLIP_CHUNK_TIMEOUT_S,
            stopped,
            request=context.request,
            error_message=(
                "That clip could not be made bigger. Try again, or make the "
                "clip shorter or smaller."
            ),
        )
        made = _comfy_outputs(
            {key: value for key, value in outputs.items() if str(key) == save_id[0]}
        )
        if not made:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        data = await self.fetch_view_bytes(made[0])
        path = work / f"up-{number:04d}.mp4"
        path.write_bytes(data)
        self._delete_owned_output(made[0])
        return path

    def _fetch_clip_upscale(
        self, external_id: str, destination: Path
    ) -> FetchResult:
        """The finished bigger clip, moved into the job's own folder."""

        source = self._clip_outputs.pop(external_id, None)
        result = self._clip_results.pop(external_id, None) or {}
        if source is None or not source.is_file():
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        destination.mkdir(parents=True, exist_ok=True)
        target = destination / ".incoming-0.mp4"
        if target.exists():
            target.unlink()
        shutil.move(str(source), str(target))
        return FetchResult(
            files=(target,), mime_types=("video/mp4",), result=dict(result)
        )

    def _forget_clip(self, external_id: str) -> None:
        """Drop a bigger clip nobody is going to fetch."""

        self._clip_results.pop(external_id, None)
        source = self._clip_outputs.pop(external_id, None)
        if source is not None:
            try:
                source.unlink()
            except OSError:
                pass

    async def submit(self, context: SubmitContext) -> SubmitResult:
        """Hand the graph to ComfyUI and take its prompt id."""

        request = context.request
        if self._is_clip_upscale(request):
            # Before anything is uploaded: the clip goes up in chunks,
            # and never whole.
            return await self._submit_clip_upscale(context)
        uploaded = await self._upload_inputs(context)
        resolved: list[ResolvedLora] = []
        box_cut: dict[str, int] | None = None
        if self._is_image_upscale(request):
            # The size of the answer is known before the graph is made:
            # a picture that would come out too big is refused here, and
            # not in the queue of the machine.
            self._guard_upscale_size(request, context)
            graph, save_id = self.build_upscale_workflow(
                request,
                uploaded=uploaded,
                filename_prefix=f"studio-mac/{context.job_id}",
            )
        else:
            resolved = await self.resolve_loras(request)
            references = list(uploaded.get(JobInputRole.REFERENCE_IMAGES, ()))
            references += list(uploaded.get(JobInputRole.REFERENCE_IMAGE, ()))
            graph, save_id = self.build_workflow(
                request,
                reference_images=references,
                filename_prefix=f"studio-mac/{context.job_id}/image",
                loras=resolved,
            )
            graph, box_cut = self._boxed(graph, save_id, request, references, context)
        # What this render is made of is read off the graph, so the seed the
        # connector chose is the seed the render really runs with.
        recipe = _recipe_of(graph)
        # The LoRAs are recorded under the names the operator gave them,
        # not under the names of the files: the recipe is read by people.
        labels = [lora.label for lora in resolved]
        entries = recipe.get("loras")
        if isinstance(entries, list):
            for index, entry in enumerate(entries):
                if index < len(labels) and labels[index]:
                    entry["lora_name"] = labels[index]
            if entries:
                recipe["lora_name"] = entries[0].get("lora_name")
        # The builder named the node that writes the result: only its
        # files are taken.
        if save_id:
            recipe[OUTPUT_NODES_KEY] = [str(save_id)]
        if box_cut:
            recipe["box"] = box_cut
        prompt_id = await self._queue_prompt(graph, request)
        self._recipes[prompt_id] = recipe
        return SubmitResult(external_id=prompt_id)

    async def _upload_inputs(
        self, context: SubmitContext
    ) -> dict[JobInputRole, list[str]]:
        """The ComfyUI names of every typed input, kept under its role."""

        found: dict[JobInputRole, list[str]] = {}
        for item in context.inputs:
            # Every upload carries its job's name: two jobs never share a
            # file on the machine, so a later job cannot overwrite the
            # picture of one still waiting in its queue.
            name = await self._upload_reference(
                item.path, is_pose=item.is_pose,
                upload_name=f"{context.job_id}-{item.path.name}",
            )
            self._remember_upload(context.job_id, name)
            found.setdefault(item.role, []).append(name)
        return found

    async def _upload_reference(
        self,
        path: Path,
        *,
        is_pose: bool = False,
        upload_name: str | None = None,
    ) -> str:
        """One reference picture to ComfyUI, and the name it is known by."""

        data = path.read_bytes()
        mime_type = _MIME_BY_SUFFIX.get(path.suffix.lower(), "image/png")
        upload_name = str(upload_name or path.name)
        if is_pose:
            named = Path(upload_name)
            upload_name = f"{named.stem}-pose{named.suffix}"
        try:
            response = await self._request(
                "POST",
                "/upload/image",
                files={"image": (upload_name, data, mime_type)},
                data={
                    "type": "input",
                    "subfolder": INPUT_SUBFOLDER,
                    "overwrite": "true",
                },
                timeout=PAYLOAD_TIMEOUT,
            )
        except httpx.HTTPError as exc:
            LOGGER.error("comfy upload failed: %s", sanitize_exception(exc))
            raise self._unreachable() from exc
        if response.status_code != 200:
            raise self._refused(response)
        try:
            document = response.json()
        except ValueError as exc:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            ) from exc
        if not isinstance(document, dict):
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        name = str(document.get("name") or upload_name).strip()
        subfolder = str(document.get("subfolder") or INPUT_SUBFOLDER).strip()
        return f"{subfolder}/{name}" if subfolder else name

    def _remember_upload(self, job_id: str, known: str) -> None:
        """Note an upload of this job, so ``release_job`` can delete it."""

        self._uploads.setdefault(job_id, []).append(known)

    def _delete_owned_input(self, known: str) -> None:
        """Delete one upload this studio made to ComfyUI's input folder.

        Only a name ComfyUI gave back for an upload of ours is passed in
        here, and it must be a single file directly under the studio's own
        input subfolder: anything else is refused. Nothing is globbed.
        """

        if self._remote:
            # ComfyUI has no delete call, and a ComfyUI somewhere else may
            # be shared: its input folder is cleaned up on that machine by
            # the operator, never from here.
            return
        folder, _, filename = str(known).partition("/")
        if (
            folder != INPUT_SUBFOLDER
            or not filename
            or "/" in filename
            or "\\" in filename
            or filename in (".", "..")
        ):
            return
        output_root = getattr(self._settings, "comfy_output_root", None)
        if not output_root or str(output_root) in ("", "."):
            return
        # ComfyUI keeps "input" beside "output": the folder is derived from
        # the output folder the studio is already set up with.
        owned = Path(output_root).expanduser().parent / "input" / INPUT_SUBFOLDER
        try:
            path = ffmpeg_tools.inside_root(owned, owned / filename)
        except (ValueError, OSError):
            return
        try:
            if path.is_file():
                path.unlink()
        except OSError as exc:
            LOGGER.error("comfy input cleanup failed: %s", sanitize_exception(exc))

    def _forget_upload(self, job_id: str, known: str) -> None:
        """Delete one upload of a job right away and stop remembering it."""

        names = self._uploads.get(job_id)
        if names and known in names:
            names.remove(known)
            if not names:
                self._uploads.pop(job_id, None)
        self._delete_owned_input(known)

    def release_job(self, job_id: str) -> None:
        """The job ended (completed, failed or cancelled): delete its uploads."""

        for known in self._uploads.pop(job_id, []):
            self._delete_owned_input(known)

    async def _queue_prompt(
        self, graph: Mapping[str, Any], request: JobSubmitRequest
    ) -> str:
        """Hand one graph to ComfyUI and take its prompt id."""

        prompt: Mapping[str, Any] = graph
        try:
            response = await self._request(
                "POST", "/prompt", json={"prompt": prompt}, timeout=PAYLOAD_TIMEOUT
            )
        except httpx.HTTPError as exc:
            LOGGER.error("comfy submit failed: %s", sanitize_exception(exc))
            raise self._unreachable() from exc
        if response.status_code != 200:
            raise self._refused(response)
        try:
            document = response.json()
        except ValueError as exc:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            ) from exc
        if not isinstance(document, dict) or document.get("error"):
            raise StudioMacError(
                "comfyui_unavailable",
                friendly_message("comfyui_unavailable"),
                status=503,
            )
        prompt_id = str(document.get("prompt_id") or "").strip()
        if not prompt_id:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        return prompt_id

    # -- the poll -----------------------------------------------------------

    def _render_failed(self, external_id: str, status: dict[str, Any]) -> PollResult:
        """A render ComfyUI stopped with an error, said for the machine it ran on.

        The cause keeps only the node class and exception, never the
        prompt. File paths are shortened before the person sees them.
        """

        node = kind = detail = ""
        for message in status.get("messages") or []:
            if (
                isinstance(message, (list, tuple))
                and len(message) == 2
                and message[0] == "execution_error"
                and isinstance(message[1], dict)
            ):
                node = str(message[1].get("node_type") or "")
                kind = str(message[1].get("exception_type") or "")
                detail = str(message[1].get("exception_message") or "")
                break
        LOGGER.error(
            "comfy render failed: prompt=%s node=%s %s: %s",
            external_id,
            node or "?",
            kind or "?",
            sanitize_text(detail, limit=300),
        )
        machine = self._settings.comfy_label
        message = f"{machine} ran into an error with that job. Try again."
        cause = ": ".join(part for part in (node, detail) if part)
        # Quoted paths can contain spaces; unquoted paths end at a space.
        # Keep the file name, not the folders on either machine.
        cause = re.sub(
            r'''(["'])(?:[A-Za-z]:[\\/]|/|\\\\)(.*?)\1''',
            lambda match: match[1] + re.split(r"[\\/]", match[2])[-1] + match[1],
            cause,
        )
        cause = re.sub(
            r'''(?<!\w)(?:[A-Za-z]:[\\/]|/|\\\\)[^\s"'<>]+''',
            lambda match: re.split(r"[\\/]", match[0])[-1],
            cause,
        )
        cause = sanitize_text(cause, limit=300).strip()
        if cause:
            message += f" {machine} stopped at {cause}"
        return PollResult(
            state=JobState.FAILED,
            error_code="render_failed",
            error_message=message,
        )

    async def poll(self, external_id: str) -> PollResult:
        """Ask the history whether the render is done.

        A machine that is busy or a network that blinks does not stop the
        render: a few failed polls in a row are waited out. A machine
        that is really gone is not waited for until the deadline: after
        a few failures in a row the render is called off and the reason
        is said.
        """

        if external_id in self._clip_results:
            return PollResult(
                state=JobState.COMPLETED, result=dict(self._clip_results[external_id])
            )
        try:
            response = await self._request(
                "GET", f"/history/{external_id}", timeout=POLL_TIMEOUT
            )
        except httpx.HTTPError as exc:
            LOGGER.error("comfy poll failed: %s", sanitize_exception(exc))
            return self._poll_failed(external_id)
        if response.status_code != 200:
            if response.status_code in (401, 403):
                # The token is wrong: there is nothing to wait for.
                self._poll_failures.pop(external_id, None)
                return PollResult(
                    state=JobState.FAILED,
                    error_code="comfyui_unauthorized",
                    error_message=friendly_message("comfyui_unauthorized"),
                )
            return self._poll_failed(external_id)
        try:
            document = response.json()
        except ValueError:
            return self._poll_failed(external_id)
        if not isinstance(document, dict):
            return self._poll_failed(external_id)
        self._poll_failures.pop(external_id, None)
        entry = document.get(external_id)
        if not isinstance(entry, dict):
            if await self._is_lost(external_id):
                return PollResult(
                    state=JobState.FAILED,
                    error_code="comfyui_lost_job",
                    error_message=friendly_message("comfyui_lost_job"),
                )
            return PollResult(state=JobState.RUNNING, retry_after_s=1.0)
        self._lost_checks.pop(external_id, None)
        if external_id not in self._recipes:
            # A render that was running when this product stopped is picked
            # up again; ComfyUI still knows the graph it was given.
            graph = _history_graph(entry)
            if graph is not None:
                outputs = _history_output_nodes(graph)
                if not outputs:
                    return PollResult(
                        state=JobState.FAILED,
                        error_code="connector_bad_response",
                        error_message=(
                            "This render's intended output could not be recovered."
                        ),
                    )
                recipe = _recipe_of(graph)
                recipe[OUTPUT_NODES_KEY] = outputs
                self._recipes[external_id] = recipe
        status = entry.get("status") if isinstance(entry.get("status"), dict) else {}
        if str(status.get("status_str") or "") == "error":
            return self._render_failed(external_id, status)
        outputs = entry.get("outputs")
        history_completed = bool(status.get("completed"))
        if history_completed or isinstance(outputs, dict):
            if not isinstance(outputs, dict):
                outputs = {}
            result: dict[str, Any] = {
                "outputs": outputs,
                "prompt_id": external_id,
                "history_completed": history_completed,
            }
            return PollResult(
                state=JobState.COMPLETED,
                result=result,
            )
        return PollResult(state=JobState.RUNNING, retry_after_s=1.0)

    async def _is_lost(self, external_id: str) -> bool:
        """Whether ComfyUI has forgotten this render.

        A render with no history yet is normally still in ComfyUI's queue.
        One that is in neither (ComfyUI restarted and its queue, kept in
        memory, went with it) would be waited for until the deadline. It
        is called lost when it is missing from both on
        ``LOST_CHECKS`` checks in a row, ``LOST_CHECK_S`` apart; the queue
        is asked at most that often, not on every poll.
        """

        now = time.monotonic()
        last, misses = self._lost_checks.get(external_id, (0.0, 0))
        if now - last < LOST_CHECK_S:
            return False
        running = await self._queue_prompt_ids("queue_running")
        waiting = await self._queue_prompt_ids("queue_pending")
        if running is None or waiting is None or external_id in running or external_id in waiting:
            self._lost_checks[external_id] = (now, 0)
            return False
        misses += 1
        if misses < LOST_CHECKS:
            self._lost_checks[external_id] = (now, misses)
            return False
        self._lost_checks.pop(external_id, None)
        LOGGER.error("a render is in neither the history nor the queue of ComfyUI")
        return True

    def _poll_failed(self, external_id: str) -> PollResult:
        """What a poll that could not be answered means.

        The first few failures are waited out: a network blinks, and a
        busy machine answers late. When the failures keep coming the
        render is called off, and the reason is said.
        """

        failures = self._poll_failures.get(external_id, 0) + 1
        self._poll_failures[external_id] = failures
        if failures < MAX_POLL_FAILURES:
            return PollResult(state=JobState.RUNNING, retry_after_s=2.0)
        self._poll_failures.pop(external_id, None)
        return PollResult(
            state=JobState.FAILED,
            error_code="comfyui_unreachable",
            error_message=friendly_message("comfyui_unreachable"),
        )

    # -- the fetch ----------------------------------------------------------

    def _boxed(
        self,
        graph: dict[str, Any],
        save_id: str,
        request: JobSubmitRequest,
        references: Sequence[str],
        context: SubmitContext,
        *,
        box: tuple[float, float, float, float] | None = None,
    ) -> tuple[dict[str, Any], dict[str, int] | None]:
        """Redo a box: only the box of the first picture is redrawn."""

        if box is None and request.edit_box is not None:
            given = request.edit_box
            box = (given.x, given.y, given.width, given.height)
        if box is None or not references or request.capability != "edit":
            return graph, None
        try:
            return workflows_box.apply_box(
                graph,
                save_id=str(save_id),
                source_name=references[0],
                image_size=_picture_size(context),
                box=box,
            )
        except ValueError as exc:
            raise StudioMacError(
                "invalid_request",
                "That box cannot be redrawn on this picture.",
                status=422,
                public=True,
            ) from exc

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        """The finished media, written into the job's own folder."""

        if external_id in self._clip_outputs:
            return self._fetch_clip_upscale(external_id, destination)
        # The numbers of the render are kept: the recipe of the graph
        # takes the place of the result here, and the time the machine
        # ran is one of the numbers.
        metadata = _metadata_of(result)
        outputs = result.get("outputs") if isinstance(result, dict) else None
        outputs = outputs if isinstance(outputs, dict) else {}
        # The final node the builder named, when this Mac still knows it
        # (it does not after a restart): previews and in-between files of
        # the graph are never results. A named node that wrote nothing is
        # a failed render, never a reason to take the in-between files.
        # Only when no node is known is every written file a result.
        wanted = (self._recipes.get(external_id) or {}).get(OUTPUT_NODES_KEY) or []
        if wanted:
            chosen = {
                key: value for key, value in outputs.items() if str(key) in wanted
            }
            media = _comfy_outputs(chosen)
        else:
            media = _comfy_outputs(outputs)
        if not media:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        destination.mkdir(parents=True, exist_ok=True)
        files: list[Path] = []
        mime_types: list[str] = []
        for ordinal, output in enumerate(media):
            data = await self.fetch_view_bytes(output)
            suffix = Path(output.filename).suffix.lower() or ".bin"
            mime_type = _MIME_BY_SUFFIX.get(suffix, "application/octet-stream")
            path = destination / f".incoming-{ordinal}{suffix}"
            path.write_bytes(data)
            files.append(path)
            mime_types.append(mime_type)
        # ComfyUI's own copies stay until the runner has stored the job's
        # artifacts: only then are they safe to delete.
        self._pending_outputs[external_id] = list(media)
        result: dict[str, Any] = dict(self._recipes.pop(external_id, None) or {})
        result.update(metadata)
        result["outputs"] = outputs or {}
        return FetchResult(
            files=tuple(files),
            mime_types=tuple(mime_types),
            result=result,
        )

    async def finalize(self, external_id: str) -> None:
        """Delete the ComfyUI copies of a finished render.

        The runner calls this once the job's own artifacts are stored and the
        job is completed: the copies are only removed when the picture is
        safe. The job's own folder goes with them, when it is empty.
        """

        for output in self._pending_outputs.pop(external_id, []):
            self._delete_owned_output(output)

    async def fetch_view_bytes(self, output: ComfyOutput) -> bytes:
        """The bytes of one picture or video ComfyUI wrote."""

        try:
            response = await self._request(
                "GET",
                "/view",
                params={
                    "filename": output.filename,
                    "subfolder": output.subfolder,
                    "type": output.type,
                },
                timeout=PAYLOAD_TIMEOUT,
            )
        except httpx.HTTPError as exc:
            LOGGER.error("comfy view failed: %s", sanitize_exception(exc))
            raise self._unreachable() from exc
        if response.status_code in (401, 403):
            raise self._refused(response)
        if response.status_code != 200:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        return response.content

    def may_delete_comfy_output(self, output_path: Path) -> bool:
        """Whether this connector owns the file and may delete it.

        Only the files under the connector's own output folder - the pictures
        this product made - may be deleted. Anything else belongs to
        somebody else. A ComfyUI somewhere else keeps its own folder: its
        copies are cleaned up on that machine, not from here.
        """

        if self._remote:
            return False
        try:
            root = self._settings.comfy_owned_output_root.resolve()
            target = Path(output_path).resolve()
        except OSError:
            return False
        return target != root and root in target.parents

    def _delete_owned_output(self, output: ComfyOutput) -> None:
        """Delete the ComfyUI copy of a picture this product made."""

        if self._remote:
            # The copies stay on the ComfyUI machine: they are cleaned up
            # there, by the operator.
            return
        path = self._settings.comfy_output_root / output.subfolder / output.filename
        if not self.may_delete_comfy_output(path):
            return
        try:
            path.unlink()
        except OSError as exc:
            LOGGER.error("comfy output cleanup failed: %s", sanitize_exception(exc))
            return
        # The job's own folder, once empty (never the owned root itself).
        parent = path.parent
        if parent != self._settings.comfy_owned_output_root and self.may_delete_comfy_output(parent):
            try:
                parent.rmdir()
            except OSError:
                pass  # not empty, or already gone: leave it

    # -- the cancel ---------------------------------------------------------

    async def cancel(self, external_id: str) -> None:
        """Ask ComfyUI to stop the render.

        A ComfyUI on this Mac is interrupted: nothing else runs here. A
        ComfyUI somewhere else may be shared with other work, so the
        queue is asked first: the render is only interrupted when it is
        the one that is running, and otherwise it is taken out of the
        queue of the other machine.
        """

        if external_id in self._clip_results:
            self._forget_clip(external_id)
            return
        self._recipes.pop(external_id, None)
        # The copies of a render that never completed are left where they
        # are: nothing of this job was stored yet.
        self._pending_outputs.pop(external_id, None)
        self._poll_failures.pop(external_id, None)
        await self._cancel_remote(external_id)
        deadline = time.monotonic() + CANCEL_CONFIRM_S
        while time.monotonic() < deadline:
            running = await self._queue_prompt_ids("queue_running")
            waiting = await self._queue_prompt_ids("queue_pending")
            if (
                running is not None
                and waiting is not None
                and external_id not in running
                and external_id not in waiting
            ):
                return
            await asyncio.sleep(CANCEL_CONFIRM_STEP_S)
        raise StudioMacError(
            "connector_unavailable",
            "The render could not be confirmed stopped.",
            status=503,
        )

    async def _cancel_remote(self, external_id: str) -> None:
        """Stop one render on a ComfyUI that may be shared."""

        running = await self._queue_prompt_ids("queue_running")
        if running is not None and external_id in running:
            try:
                await self._request("POST", "/interrupt")
            except httpx.HTTPError as exc:
                LOGGER.error("comfy cancel failed: %s", sanitize_exception(exc))
            return
        # It is not running: take it out of the queue of the other machine.
        try:
            await self._request("POST", "/queue", json={"delete": [external_id]})
        except httpx.HTTPError as exc:
            LOGGER.error("comfy cancel failed: %s", sanitize_exception(exc))

    async def _queue_prompt_ids(self, kind: str) -> list[str] | None:
        """The prompt ids in one queue of ComfyUI, or None.

        The running queue and the waiting queue are asked for by name:
        ComfyUI answers with the number, the prompt id and the graph.
        """

        try:
            response = await self._request("GET", "/queue")
        except httpx.HTTPError as exc:
            LOGGER.error("comfy queue failed: %s", sanitize_exception(exc))
            return None
        if response.status_code != 200:
            return None
        try:
            document = response.json()
        except ValueError:
            return None
        if not isinstance(document, dict):
            return None
        entries = document.get(kind)
        if not isinstance(entries, list):
            return None
        found: list[str] = []
        for entry in entries:
            prompt_id = ""
            if isinstance(entry, dict):
                prompt_id = str(entry.get("prompt_id") or "").strip()
            elif isinstance(entry, (list, tuple)) and len(entry) > 1:
                prompt_id = str(entry[1] or "").strip()
            if prompt_id and prompt_id not in found:
                found.append(prompt_id)
        return found

    # -- the state ----------------------------------------------------------

    async def refresh_gpu(self) -> GpuFacts | None:
        """Ask ComfyUI which device it draws with.

        The answer is kept, so that the interface may show the device
        without asking ComfyUI again. A ComfyUI that cannot answer leaves
        the last answer alone.
        """

        try:
            response = await self._request("GET", "/system_stats")
        except httpx.HTTPError as exc:
            LOGGER.error("comfy device check failed: %s", sanitize_exception(exc))
            return self._gpu
        if response.status_code != 200:
            return self._gpu
        try:
            document = response.json()
        except ValueError:
            return self._gpu
        self._gpu = _gpu_of(document)
        self._version = _version_of(document)
        return self._gpu

    def gpu(self) -> GpuFacts | None:
        """The device ComfyUI draws with, as it last reported it."""

        return self._gpu

    async def server_version(self) -> str | None:
        """The version of the picture service, or None when it says none.

        ComfyUI publishes its version in ``/system_stats``. The answer
        is kept, so that the interface may show it without asking again.
        """

        if not self._version:
            await self.refresh_gpu()
        return self._version

    async def probe(self) -> ConnectorSpec:
        """The public state of the picture service, checked against ComfyUI."""

        reason = (
            "The picture service on this Mac is not answering."
            if not self._remote
            else "The picture service is not answering."
        )
        try:
            response = await self._request("GET", "/system_stats")
        except httpx.HTTPError as exc:
            LOGGER.error("comfy probe failed: %s", sanitize_exception(exc))
            return dataclasses.replace(
                self.spec,
                health=ConnectorState.DOWN,
                health_reason=reason,
            )
        if response.status_code != 200:
            return dataclasses.replace(
                self.spec,
                health=ConnectorState.DOWN,
                health_reason=reason,
            )
        try:
            document = response.json()
        except ValueError:
            document = None
        if document is not None:
            self._gpu = _gpu_of(document)
            self._version = _version_of(document)
        return dataclasses.replace(self.spec, health=ConnectorState.ACTIVE)

    async def refresh_snapshot(self) -> None:
        """Ask ComfyUI what it holds, once, at the start.

        The answer is kept for a while: the settings screen must not
        wait for a slow machine every time it opens. The two questions
        go out together, so that a slow machine is waited for once and
        not twice.
        """

        outcomes = await asyncio.gather(
            self.refresh_installed(),
            self._node_classes(force=True),
            return_exceptions=True,
        )
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                LOGGER.warning(
                    "the snapshot could not be read: %s", sanitize_exception(outcome)
                )

    async def refresh_installed(self) -> None:
        """Ask ComfyUI which model files it holds, family by family.

        A family is installed when every file of it is there. When
        ComfyUI cannot answer, the family is unknown - not missing. The
        whole answer is bounded: a machine that is slow, or gone, must
        not hold the settings screen.
        """

        deadline = time.monotonic() + SNAPSHOT_BUDGET_S
        found: dict[str, list[str] | None] = {}

        async def names_of(folder: str) -> list[str] | None:
            """The files ComfyUI keeps in one folder, asked once."""

            if folder in found:
                return found[folder]
            if time.monotonic() > deadline:
                found[folder] = None
                return None
            found[folder] = await self._model_names(folder)
            return found[folder]

        specs = families(self._settings)
        for family in specs:
            present = True
            known = True
            for file in family.files:
                names = await names_of(comfy_folder(file))
                if names is None:
                    known = False
                    continue
                if file.name not in names:
                    present = False
            self._installed[family.id] = present if known else None
        # The folders of the sizes are asked for as well: the settings
        # screen says which files of which size are there.
        for folder in tier_folders(specs):
            await names_of(folder)
        # The files of the upscale are asked for as well.
        await names_of(UPSCALE_MODEL_FOLDER)
        self._model_files = found
        self._installed_at = time.monotonic()

    async def model_files(self) -> dict[str, list[str] | None]:
        """The model files ComfyUI holds, by folder.

        The answer is the one the snapshot keeps: the settings screen
        must not ask a slow machine again every time it opens. A folder
        ComfyUI did not answer for is None: unknown, not empty.
        """

        if not _fresh(self._installed_at):
            await self.refresh_installed()
        return dict(self._model_files)

    async def models_status(self) -> list[dict[str, Any]]:
        """The model files every family needs, and whether ComfyUI holds them.

        ``present`` is None when ComfyUI cannot answer - that is "unknown",
        not "missing".
        """

        if not _fresh(self._installed_at):
            await self.refresh_installed()
        rows: list[dict[str, Any]] = []
        for family in families(self._settings):
            for file in family.files:
                folder = comfy_folder(file)
                names = self._model_files.get(folder)
                if folder not in self._model_files:
                    names = await self._model_names(folder)
                rows.append(
                    {
                        "folder": folder,
                        "name": file.name,
                        "present": None if names is None else file.name in names,
                        "family": family.id,
                        "family_label": family.label,
                        "size_bytes": file.size_bytes,
                        "sha256": file.sha256,
                        "source": file.source,
                    }
                )
        return rows

    async def _model_names(
        self,
        folder: str,
        *,
        base: str | None = None,
        auth_header: str = "",
        token: str = "",
    ) -> list[str] | None:
        """The files ComfyUI keeps in one model folder, or None.

        The list comes from ``/models/<folder>``. A ComfyUI that does
        not have that route is asked through ``/object_info`` instead:
        the loader nodes name the files they may load.
        """

        try:
            response = await self._request(
                "GET",
                f"/models/{folder}",
                base=base,
                auth_header=auth_header,
                token=token,
            )
        except httpx.HTTPError as exc:
            LOGGER.error("comfy model list failed: %s", sanitize_exception(exc))
            return None
        if response.status_code == 200:
            try:
                document = response.json()
            except ValueError:
                document = None
            if isinstance(document, list):
                return [str(item) for item in document]
        # The route is not there: ask the nodes what they may load.
        return await self._model_names_from_nodes(
            folder, base=base, auth_header=auth_header, token=token
        )

    async def _model_names_from_nodes(
        self,
        folder: str,
        *,
        base: str | None = None,
        auth_header: str = "",
        token: str = "",
    ) -> list[str] | None:
        """The files of one folder, as the loader nodes name them."""

        document = await self._object_info(
            base=base, auth_header=auth_header, token=token
        )
        if document.document is None:
            return None
        wanted = {folder} | _sibling_folders(folder)
        found: set[str] = set()
        for node in document.document.values():
            if not isinstance(node, dict):
                continue
            inputs = node.get("input")
            if not isinstance(inputs, dict):
                continue
            for section_name in ("required", "optional"):
                section = inputs.get(section_name)
                if not isinstance(section, dict):
                    continue
                for entry in section.values():
                    if not isinstance(entry, list) or not entry:
                        continue
                    choices = entry[0]
                    if not isinstance(choices, list):
                        continue
                    for choice in choices:
                        if not isinstance(choice, str) or "/" not in choice:
                            continue
                        head, _, tail = choice.partition("/")
                        if head in wanted and tail:
                            found.add(tail)
        if folder == UPSCALE_MODEL_FOLDER:
            # The upscale loader names its files without a folder in
            # front of them, so the walk above does not see them.
            found.update(_upscale_names_from_nodes(document.document))
        return sorted(found)

    # -- the connection test ------------------------------------------------

    async def test_connection(
        self,
        url: str,
        *,
        auth_header: str = "",
        token: str = "",
        remote: bool | None = None,
    ) -> dict[str, Any]:
        """Try one address and say what came back.

        The address is a candidate: it may be one this Mac does not run
        with yet, so it is asked on its own. Nothing is saved here, and
        the token only asks the question - it is never written down and
        never shown.
        """

        base = str(url or "").rstrip("/")
        host = urlsplit(base).hostname or ""
        answer: dict[str, Any] = {
            "ok": False,
            "code": "unreachable",
            "message": "The picture service could not be reached.",
            "host": host,
            "latency_ms": None,
            "missing": [],
        }
        started = time.monotonic()
        try:
            response = await self._request(
                "GET", "/object_info", base=base, auth_header=auth_header,
                token=token, use_saved_token=False,
            )
        except httpx.TimeoutException:
            answer["code"] = "timeout"
            answer["message"] = "The picture service took too long to answer."
            return answer
        except httpx.ConnectError as exc:
            code, message = _connect_failure(exc)
            answer["code"] = code
            answer["message"] = message
            return answer
        except httpx.HTTPError:
            return answer
        latency_ms = int((time.monotonic() - started) * 1000)
        answer["latency_ms"] = latency_ms
        if response.status_code in (401, 403):
            answer["code"] = "auth_rejected"
            answer["message"] = "The picture service refused the token."
            return answer
        if response.status_code != 200:
            answer["message"] = (
                f"The picture service answered with {response.status_code}."
            )
            return answer
        try:
            document = response.json()
        except ValueError:
            answer["code"] = "not_comfyui"
            answer["message"] = "That address did not answer like ComfyUI."
            return answer
        if not isinstance(document, dict):
            answer["code"] = "not_comfyui"
            answer["message"] = "That address did not answer like ComfyUI."
            return answer
        # It is ComfyUI. Now: does it carry what the graphs of this Mac
        # need?
        available = {str(name) for name in document}
        missing = sorted(
            name for name in self._required_node_classes() if name not in available
        )
        is_remote = self._remote if remote is None else bool(remote)
        if not is_remote and host.strip().lower() in LOOPBACK_HOSTS:
            missing.extend(
                await self._missing_model_files(
                    base, auth_header=auth_header, token=token
                )
            )
        if missing:
            answer["code"] = "missing_nodes"
            answer["message"] = (
                "ComfyUI answers, but it is missing files the pictures need."
            )
            answer["missing"] = missing
            return answer
        answer["ok"] = True
        answer["code"] = "connected"
        answer["message"] = "The picture service answered."
        return answer

    def _required_node_classes(self) -> set[str]:
        """The node classes the graphs of the families need."""

        wanted: set[str] = set()
        for family in families(self._settings):
            if family.placeholder:
                continue
            if family.node_classes is not None:
                wanted.update(family.node_classes)
                continue
            template = self._templates.get(family.id)
            if template is None:
                continue
            wanted.update(template_node_classes(template))
        return wanted

    async def _missing_model_files(
        self,
        base: str,
        *,
        auth_header: str = "",
        token: str = "",
    ) -> list[str]:
        """The model files the families need and ComfyUI does not hold."""

        missing: list[str] = []
        folders: dict[str, list[str] | None] = {}
        deadline = time.monotonic() + SNAPSHOT_BUDGET_S
        for family in families(self._settings):
            if family.placeholder:
                continue
            for file in family.files:
                folder = comfy_folder(file)
                if folder not in folders:
                    if time.monotonic() > deadline:
                        folders[folder] = None
                    else:
                        folders[folder] = await self._model_names(
                            folder, base=base, auth_header=auth_header, token=token
                        )
                names = folders[folder]
                if names is None:
                    # Unknown: the machine did not say. That is not "missing".
                    continue
                if file.name not in names:
                    missing.append(file.name)
        return missing


# -- internals ---------------------------------------------------------------


def _check_stopped(stopped: Any) -> None:
    """Stop a job that was cancelled while it waited."""

    if stopped is not None and stopped():
        raise StudioMacError("invalid_state", "The job was cancelled.", status=409)


def _fresh(stamp: float | None) -> bool:
    """Whether an answer that was cached may still be used."""

    if stamp is None:
        return False
    return (time.monotonic() - stamp) < SNAPSHOT_TTL_S


def _connect_failure(exc: httpx.HTTPError) -> tuple[str, str]:
    """What a connection that never came back was.

    The secure connection that could not be made is told apart from a
    name that does not answer and from a machine that is simply not
    there.
    """

    cause: BaseException | None = exc
    seen: set[int] = set()
    while cause is not None and id(cause) not in seen:
        seen.add(id(cause))
        if isinstance(cause, ssl.SSLError):
            return "tls_failed", "The secure connection could not be made."
        cause = cause.__cause__ or cause.__context__
    text = str(exc).lower()
    if "name or service not known" in text or "nodename" in text:
        return "unreachable", "That name does not answer."
    return "unreachable", "The picture service could not be reached."


def _sibling_folders(folder: str) -> set[str]:
    """The folders ComfyUI lists a file under, besides the one asked for.

    ComfyUI keeps the GGUF files of a kind apart from the safetensors
    of the same kind: a loader that names ``diffusion_models/x.safetensors``
    may also name ``unet_gguf/x.gguf``.
    """

    if folder == "diffusion_models":
        return {"unet_gguf"}
    if folder == "unet_gguf":
        return {"diffusion_models"}
    if folder == "text_encoders":
        return {"clip_gguf"}
    if folder == "clip_gguf":
        return {"text_encoders"}
    return set()


def _clip_failed() -> StudioMacError:
    """The one refusal of a clip that could not be made bigger."""

    return StudioMacError(
        "video_failed",
        "That clip could not be made bigger.",
        status=422,
        public=True,
    )


def _upscale_source(context: SubmitContext) -> Path | None:
    """The file of the picture an upscale reads.

    The picture is the one reference picture of the job. A job without
    one has nothing to make bigger, and the builder refuses it.
    """

    for item in context.inputs:
        if item.role in (
            JobInputRole.REFERENCE_IMAGE,
            JobInputRole.REFERENCE_IMAGES,
        ):
            return Path(item.path)
    return None


def _upscale_names_from_nodes(document: Mapping[str, Any]) -> list[str]:
    """The files of the upscale folder, as the loader node names them.

    The loader of ComfyUI names its files without a folder in front of
    them, so the walk over the choices of the nodes does not find them.
    """

    node = document.get(UPSCALE_LOADER_NODE)
    if not isinstance(node, dict):
        return []
    inputs = node.get("input")
    if not isinstance(inputs, dict):
        return []
    for section_name in ("required", "optional"):
        section = inputs.get(section_name)
        if not isinstance(section, dict):
            continue
        entry = section.get("model_name")
        if not isinstance(entry, list) or not entry:
            continue
        choices = entry[0]
        if not isinstance(choices, list):
            continue
        return [str(choice) for choice in choices if isinstance(choice, str)]
    return []


def _recipe_of(graph: Mapping[str, Any]) -> dict[str, Any]:
    """What a graph says about its render: the seed, the steps, the size.

    The seed is read off the sampler, so it is the seed the render really
    runs with - including the one this connector chose when the request did
    not name one.
    """

    recipe: dict[str, Any] = {}
    seed = _graph_seed(graph)
    if seed is not None:
        recipe["seed"] = seed
    try:
        recipe["steps"] = int(sampler_steps(graph))
    except (KeyError, TypeError, ValueError):
        pass
    width, height = _graph_size(graph)
    if width is not None:
        recipe["width"] = width
    if height is not None:
        recipe["height"] = height
    loras = _graph_loras(graph)
    if loras:
        recipe["loras"] = [
            {"lora_name": name, "lora_strength": strength}
            for name, strength in loras
        ]
        recipe["lora_name"] = loras[0][0]
        recipe["lora_strength"] = loras[0][1]
    return recipe


def _graph_loras(graph: Mapping[str, Any]) -> list[tuple[str, float]]:
    """The operator's LoRAs in a graph: the names ComfyUI knows them by,
    and how hard each of them pushes.

    They come in the order they were put into the graph, which is the
    order the operator chose them in.

    The speed LoRA of the Qwen graph is not one of the operator's own: it
    is named after the file of the model profile, and it is never part of
    the recipe.

    The LoRAs of this Mac are found by the folder they sit in.
    """

    found: list[tuple[str, float]] = []
    for node in graph.values():
        if not isinstance(node, dict):
            continue
        if node.get("class_type") != "LoraLoaderModelOnly":
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        name = str(inputs.get("lora_name") or "").strip()
        if not name.startswith(LORA_SUBFOLDER + "/"):
            continue
        try:
            strength = float(inputs.get("strength_model"))
        except (TypeError, ValueError):
            strength = 1.0
        found.append((name, strength))
    return found


def _graph_seed(graph: Mapping[str, Any]) -> int | None:
    """The seed a graph runs with."""

    for node in graph.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        if node.get("class_type") == "KSampler":
            raw = inputs.get("seed")
        elif node.get("class_type") in ("SamplerCustom", "RandomNoise"):
            raw = inputs.get("noise_seed")
        else:
            continue
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None
    return None


def _graph_size(graph: Mapping[str, Any]) -> tuple[int | None, int | None]:
    """The size a graph makes: the empty latent of a text-to-picture render.

    An edit keeps the size of its source picture, so it has no latent of its
    own and the size is not known here. A size that is a link and not a
    number is not known here either.
    """

    for node in graph.values():
        if not isinstance(node, dict):
            continue
        if node.get("class_type") not in (
            "EmptyLatentImage",
            "EmptyFlux2LatentImage",
        ):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            return None, None
        width = inputs.get("width")
        height = inputs.get("height")
        if isinstance(width, bool) or isinstance(height, bool):
            return None, None
        if not isinstance(width, int) or not isinstance(height, int):
            return None, None
        return width, height
    return None, None


def _history_graph(entry: Mapping[str, Any]) -> dict[str, Any] | None:
    """The graph ComfyUI kept for a finished prompt, when it kept one."""

    prompt = entry.get("prompt")
    if isinstance(prompt, dict):
        return dict(prompt)
    if isinstance(prompt, (list, tuple)) and len(prompt) > 2:
        graph = prompt[2]
        if isinstance(graph, dict):
            return dict(graph)
    return None


#: The numbers of a finished render that the estimate may learn from.
#: They are the only things that are kept of a render that is over.
FETCH_METADATA_KEYS: tuple[str, ...] = (
    "engine_seconds",
    "steps",
    "width",
    "height",
)


def _metadata_of(result: Any) -> dict[str, Any]:
    """The numbers of a finished render that are worth keeping."""

    if not isinstance(result, Mapping):
        return {}
    kept: dict[str, Any] = {}
    for key in FETCH_METADATA_KEYS:
        value = result.get(key)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        if isinstance(value, float) and not math.isfinite(value):
            continue
        if key == "engine_seconds" and value < 0:
            continue
        if key != "engine_seconds" and (
            not isinstance(value, int) or value <= 0
        ):
            continue
        kept[key] = value
    return kept


def _history_output_nodes(graph: Mapping[str, Any]) -> list[str]:
    """Recover the nodes builders select as final outputs after a restart."""

    titled = [
        str(node_id)
        for node_id, node in graph.items()
        if isinstance(node, Mapping)
        and str((node.get("_meta") or {}).get("title") or "").startswith("OUTPUT ")
    ]
    if len(titled) == 1:
        return titled
    videos = [
        str(node_id)
        for node_id, node in graph.items()
        if isinstance(node, Mapping) and node.get("class_type") == "SaveVideo"
    ]
    if len(videos) == 1:
        return videos
    images = [
        str(node_id)
        for node_id, node in graph.items()
        if isinstance(node, Mapping) and node.get("class_type") == "SaveImage"
    ]
    if len(images) == 1:
        return images
    return []


def _free_bytes(path: Path) -> int:
    """The free disk space of the folder the artifacts live in."""

    candidate = Path(path)
    for _step in range(4):
        try:
            return int(shutil.disk_usage(candidate).free)
        except OSError:
            parent = candidate.parent
            if parent == candidate:
                break
            candidate = parent
    return 0


def _comfy_outputs(outputs: Mapping[str, Any]) -> list[ComfyOutput]:
    """The pictures and videos a finished graph wrote."""

    found: list[ComfyOutput] = []
    for node in outputs.values():
        if not isinstance(node, dict):
            continue
        for key in ("images", "videos", "video", "gifs", "audio"):
            entries = node.get(key)
            if isinstance(entries, dict):
                entries = [entries]
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                filename = str(entry.get("filename") or "").strip()
                if not filename:
                    continue
                if Path(filename).suffix.lower() == ".safetensors":
                    continue
                # A loader of a clip (LoadVideo) lists the clip it was given
                # as one of its outputs, typed "input": it is what went in,
                # never what the graph made.
                if str(entry.get("type") or "output") == "input":
                    continue
                found.append(
                    ComfyOutput(
                        filename=filename,
                        subfolder=str(entry.get("subfolder") or ""),
                        type=str(entry.get("type") or "output"),
                    )
                )
    return found


def _table_sizes(proven: bool) -> tuple[SizeSpec, ...]:
    """The size table of an engine: every shape and every tier.

    ``proven`` says whether the engine may mark the sizes this Mac has
    made as proven. The sizes it has not made are still offered: they are
    allowed, and the interface says so in words.
    """

    return sizes.table_sizes(sizes.PROVEN_MADE if proven else sizes.PROVEN_NONE)


def _proven_sizes(table: tuple[SizeSpec, ...]) -> tuple[SizeSpec, ...]:
    """The sizes of a table that this Mac has made, in TURBO_SIZES order:
    the screen takes the first one as its default, which must stay portrait."""

    proven = {(size.width, size.height): size for size in table if size.proven}
    return tuple(proven[pair] for pair in TURBO_SIZES if pair in proven)


def _templates_of(
    workflow_template: Mapping[str, Any] | None,
    workflow_templates: Mapping[str, Mapping[str, Any]] | None,
    profile: ModelProfile,
) -> dict[str, dict[str, Any]]:
    """The workflow template of every family this Mac has.

    The template of the family that follows the model profile is pointed
    at the files of that profile. A family whose template is not here
    cannot be drawn: it is still shown, and it says that it is not set up.
    """

    templates: dict[str, dict[str, Any]] = {}
    given = dict(workflow_templates or {})
    for family in families():
        if family.placeholder or not family.template_name:
            continue
        template = given.get(family.id)
        if template is None and family.follows_profile:
            # The one template this product has always carried.
            template = workflow_template
        if template is None:
            continue
        templates[family.id] = (
            apply_profile(template, profile)
            if family.follows_profile
            else dict(template)
        )
    return templates


def _family_state(
    family: FamilySpec,
    installed: Mapping[str, bool | None],
    templates: Mapping[str, Mapping[str, Any]],
    *,
    capability_id: str,
    remote: bool = False,
    remote_label: str = "that machine",
) -> tuple[bool, str | None]:
    """Whether a family may be used here, and why it may not.

    ``installed`` says which families have their files here: True, False,
    or None when ComfyUI could not answer. A family whose files are not
    here is still published: it is shown as unavailable, and it says that
    the files have to be downloaded.

    A ComfyUI on another machine is told apart: its files are not
    downloaded here, they are installed on that machine.

    A family that follows the model profile is the one this Mac has always
    run: its files are assumed to be there when ComfyUI cannot answer.
    Every other family must prove that its files are here, and that the
    graph that draws with them is here too.
    """

    present = installed.get(f"{family.id}:{capability_id}", installed.get(family.id))
    has_template = family.id in templates
    if not family.files_must_be_present:
        ready = present is not False
        if ready:
            return True, None
        if remote:
            return False, f"That engine's files are not on {remote_label}."
        return False, _install_reason(family.unavailable_reason, remote)
    ready = present is True and has_template
    if ready:
        return True, None
    if not has_template:
        return False, family.not_set_up_reason
    if remote:
        return False, f"That engine's files are not on {remote_label}."
    return False, _install_reason(family.unavailable_reason, remote)


def _install_reason(reason: str, remote: bool) -> str:
    """Why a family may not be used, in the words of the machine that renders.

    A ComfyUI on this Mac: the files are downloaded here. A ComfyUI on
    another machine: they are installed there.
    """

    text = str(reason or "")
    if remote and text.startswith("Download "):
        return "Install these files on the ComfyUI machine"
    return text


def _engine_spec(
    family: FamilySpec,
    engine: FamilyEngine,
    capability_id: str,
    ready: bool,
    reason: str | None,
) -> EngineSpec:
    """The public state of one engine of one family."""

    min_refs, max_refs = _capability_limits(capability_id, family)
    table = _table_sizes(proven=engine.proven_sizes)
    sizes = _proven_sizes(table) if engine.proven_sizes else ()
    return EngineSpec(
        id=engine.id,
        label=engine.label,
        # The engine is published under the capability it is offered in.
        capabilities=frozenset({capability_id}),
        sizes=sizes,
        size_table=table,
        min_refs=min_refs,
        max_refs=max_refs,
        speed_lora_options=engine.speed_lora_options,
        default_speed_lora=engine.default_speed_lora,
        proven=bool(ready and engine.proven_when_ready),
        unavailable_reason=reason or engine.unproven_reason,
        family_label=family.label,
        family_id=family.id,
        multi_character_hint=engine.multi_character_hint,
    )


def _capability_limits(
    capability_id: str, family: FamilySpec
) -> tuple[int, int]:
    """The pictures a capability may carry: none, or the family's own."""

    min_refs, max_refs = CAPABILITY_LIMITS.get(capability_id, (0, 0))
    if max_refs is None:
        max_refs = family.max_refs
    return min_refs, max_refs


def wanted_speed_lora(request: Mapping[str, Any]) -> bool:
    """Whether the render asks for the speed LoRA, or follows its engine.

    The engine of the family says: an engine that has no speed LoRA
    never rides one, and an engine that has one rides it unless the
    request says otherwise.
    """

    data = request or {}
    value = data.get("speed_lora")
    if isinstance(value, bool):
        return value
    engine_id = str(data.get("engine_id") or "")
    family = family_of(engine_id, fallback=DEFAULT_FAMILY)
    engine = family.engine(engine_id)
    if engine is None:
        return engine_id != "standard"
    if not engine.speed_lora_options:
        return False
    return bool(engine.default_speed_lora)


def effective_speed_lora(
    request: Mapping[str, Any],
    *,
    remote: bool = False,
    profile: ModelProfile | None = None,
    model_files: Mapping[str, Any] | None = None,
) -> bool:
    """Whether the speed LoRA can ride on the connected machine.

    A machine that is not this one holds no speed LoRA of the Mac: its
    graphs run the standard sampling of the profile instead. When the
    selected profile names one and the file list of the machine does
    not, the same is true.
    """

    wanted = wanted_speed_lora(request)
    if not wanted or not remote or profile is None or profile.lora is None:
        return wanted
    names = (model_files or {}).get("loras")
    if names is None:
        return wanted
    return profile.lora.name in names


def _upscale_engines(names: Sequence[str]) -> tuple[str, ...]:
    """The engines whose file the machine holds."""

    held = {str(item).rsplit("/", 1)[-1] for item in names}
    return tuple(
        engine_id
        for engine_id, file in workflows_upscale.ENGINE_FILES.items()
        if file in held
    )


def _upscale_ready(model_files: Mapping[str, list[str] | None]) -> bool:
    """Whether the service holds a file of the upscale.

    The upscaler is only offered when one of its files is there: without
    a file the machine cannot make a picture bigger.
    """

    names = model_files.get(UPSCALE_MODEL_FOLDER)
    if not names:
        return False
    return bool(_upscale_engines(names))


def _upscale_capability(
    model_files: Mapping[str, list[str] | None],
) -> CapabilitySpec | None:
    """The bigger picture the Real-ESRGAN of the service makes.

    One engine for every file the machine holds: a machine without the
    4x file does not offer the 4x engine. Without any file the whole
    capability is not published at all.
    """

    names = model_files.get(UPSCALE_MODEL_FOLDER) or []
    engines = tuple(
        EngineSpec(
            id=engine_id,
            label=workflows_upscale.ENGINE_LABELS[engine_id],
            capabilities=frozenset({UPSCALE_CAPABILITY}),
            sizes=(),
            min_refs=1,
            max_refs=1,
            )
        for engine_id in _upscale_engines(names)
    )
    if not engines:
        return None
    return CapabilitySpec(
        id=UPSCALE_CAPABILITY,
        media_type=MediaType.IMAGE,
        min_refs=1,
        max_refs=1,
        engines=engines,
        free=True,
    )


def _clip_upscale_capability(
    model_files: Mapping[str, list[str] | None],
) -> CapabilitySpec | None:
    """The bigger clip the Real-ESRGAN of the service makes.

    It is the ``upscale`` of the studio (the one Venice offers too), made
    free on the ComfyUI of this Mac: the clip is cut into
    chunks and each chunk is made bigger on its own. Its engines are the
    ones of the picture upscaler, and they are there under the same rule:
    only when their file is.
    """

    names = model_files.get(UPSCALE_MODEL_FOLDER) or []
    engine_ids = _upscale_engines(names)
    if not engine_ids:
        return None
    return CapabilitySpec(
        id=Operation.UPSCALE.value,
        media_type=MediaType.VIDEO,
        min_refs=1,
        max_refs=1,
        engines=tuple(
            EngineSpec(
                id=engine_id,
                label=workflows_upscale.ENGINE_LABELS[engine_id],
                capabilities=frozenset({Operation.UPSCALE.value}),
                sizes=(),
                min_refs=1,
                max_refs=1,
            )
            for engine_id in engine_ids
        ),
        operation=Operation.UPSCALE,
        required_roles=frozenset({JobInputRole.SOURCE_VIDEO}),
        input_slots=(
            InputSlot(
                JobInputRole.SOURCE_VIDEO,
                required=True,
                max_count=1,
                max_seconds=float(workflows_upscale.MAX_CLIP_SECONDS),
            ),
        ),
        max_reference_videos=1,
        models=tuple(ModelSpec(id=item, engine_id=item) for item in engine_ids),
        prompt_required=False,
        free=True,
    )




def _local_spec(
    settings: Settings,
    installed: Mapping[str, bool | None] | None = None,
    templates: Mapping[str, Mapping[str, Any]] | None = None,
    model_files: Mapping[str, list[str] | None] | None = None,
) -> ConnectorSpec:
    """The public state of the picture service.

    Every family says for itself: its engines, its files, its template,
    the nodes its graph needs and why it may not be used here.

    The name and the privacy of the service are told apart. A ComfyUI on
    this Mac is "This Mac", and the pictures never leave. A ComfyUI on the
    operator's own network is "Your ComfyUI", and the pictures stay in the
    house: no consent is asked for every picture. A ComfyUI in the world
    is asked for the consent that every off-box service needs.
    """

    known = dict(installed or {})
    given = dict(templates or {})
    remote = bool(settings.comfy_is_remote)
    has_upscale = _upscale_ready(model_files or {})
    capabilities: list[CapabilitySpec] = []
    for capability_id in ("t2i", "edit"):
        engines: list[EngineSpec] = []
        for family in families():
            if family.placeholder:
                continue
            ready, reason = _family_state(
                family,
                known,
                given,
                capability_id=capability_id,
                remote=remote,
                remote_label=settings.comfy_label,
            )
            for engine in family.engines:
                if capability_id not in engine.capabilities:
                    continue
                engines.append(
                    _engine_spec(family, engine, capability_id, ready, reason)
                )
        if not engines:
            continue
        capabilities.append(
            CapabilitySpec(
                id=capability_id,
                media_type=MediaType.IMAGE,
                min_refs=min(engine.min_refs for engine in engines),
                max_refs=max(engine.max_refs for engine in engines),
                engines=tuple(engines),
                # A picture drawn by a ComfyUI of the house costs nothing,
                # the same as its clips: the screens say "Free".
                free=True,
            )
        )
    if has_upscale:
        upscale = _upscale_capability(model_files or {})
        if upscale is not None:
            capabilities.append(upscale)
        clip_upscale_spec = _clip_upscale_capability(model_files or {})
        if clip_upscale_spec is not None:
            capabilities.append(clip_upscale_spec)
    if not remote:
        label = "This Mac"
        privacy = PrivacyClass.LOCAL_ONLY
    elif settings.comfy_is_public:
        label = settings.comfy_label
        privacy = PrivacyClass.OFFBOX_MEDIA
    else:
        label = settings.comfy_label
        privacy = PrivacyClass.PRIVATE_NETWORK
    return ConnectorSpec(
        id=COMFY_CONNECTOR_ID,
        label=label,
        kind=ConnectorKind.LOCAL,
        privacy_class=privacy,
        capabilities=tuple(capabilities),
        configured=settings.comfy_enabled,
        enabled=settings.comfy_enabled,
        key_present=bool(settings.comfy_auth_token),
        concurrency=1,
        poll_timeout_s=settings.poll_timeout_s,
        cost_hint="No API charge",
        latency_hint=(
            "Turbo about 4 min; Edit about 5 min with one picture, about 12 "
            "with three (about 14 without the speed LoRA); Klein about 1 min; "
            "Krea not measured on this Mac yet"
        ),
        health=ConnectorState.ACTIVE if settings.comfy_enabled else ConnectorState.DISABLED,
        health_reason=(
            None
            if settings.comfy_enabled
            else "The picture service is turned off."
        ),
    )


def _picture_size(context: SubmitContext) -> tuple[int, int]:
    """The width and height of the job's first picture, read from its file."""

    from PIL import Image

    first = next(
        (item for item in context.inputs if item.media_type == "image"), None
    )
    if first is None:
        raise StudioMacError(
            "invalid_request", "Redo a box needs a picture.", status=422, public=True
        )
    with Image.open(first.path) as picture:
        return picture.size
