"""The connector protocol and the transport-neutral result models.

This module is the bottom of the package: it knows the job request model and
nothing else. The spec dataclasses (``ConnectorSpec`` and friends) live in
``studio_mac.registry`` so that the registry owns them; the annotation below
is therefore a forward reference and is never evaluated at runtime. Nothing
here may import the registry, the runner or the app - that would close a
circle.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Mapping, Protocol, Sequence, runtime_checkable

from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import JobInputRole, JobInputSource, JobState, JobSubmitRequest


@dataclass(frozen=True, slots=True)
class StagedInput:
    """One input of a job, staged next to it.

    The role says what the input is for, the source says where it came
    from, and the path is the file the runner staged for it. The hash is
    the one of the bytes that were staged.
    """

    role: JobInputRole
    source: JobInputSource
    source_id: str
    artifact_id: str | None
    ordinal: int
    path: Path
    media_type: Literal["image", "video", "audio"]
    sha256: str
    #: Local image workflows use the upload name to apply the smaller pose
    #: encoder size.  This metadata keeps that established behaviour while
    #: the staged filename itself follows the typed-input contract.
    is_pose: bool = False
    #: The address the input came from, when it has one that a provider
    #: may read over https. It is empty for the inputs of this Mac: the
    #: studio never invents an address of its own for a provider.
    source_url: str | None = None
    #: The measured length of a video input, when its library or artifact
    #: record has one. Pictures and unmeasured clips leave it empty.
    duration_s: float | None = None


@dataclass(frozen=True, slots=True)
class SubmitContext:
    """What a connector is handed when a job starts.

    ``artifact_dir`` is the job's own folder under the artifacts root. A
    connector writes what it fetched into it as ``.incoming-*`` files, and
    the runner moves them into their durable place afterwards.

    ``inputs`` are the typed inputs of the job, already staged and
    already hashed. A connector reads the media of the job from here and
    not from the names of the files.
    """

    job_id: str
    request: JobSubmitRequest
    artifact_dir: Path
    inputs: tuple[StagedInput, ...] = ()
    #: Whether the job was cancelled while the connector is still in
    #: submit (a connector that waits or runs a step first asks it).
    cancelled: Any = None
    #: Says how far a long submit has come, as short words for the person
    #: ("Piece 3 of 12, about 4 min left"); ``None`` clears them. The
    #: runner keeps the words in memory while the job runs and the job API
    #: and the queue return them. A connector that has nothing to say
    #: never calls it.
    report_progress: Any = None


@dataclass(frozen=True, slots=True)
class SubmitResult:
    """The answer to a submission.

    The provider request id is the name the provider gave the work. It
    is kept beside the external id of this product, so that a job may be
    found again at the provider.
    """

    external_id: str
    provider_request_id: str | None = None
    initial_state: JobState = JobState.SUBMITTED


@dataclass(frozen=True, slots=True)
class PollResult:
    """The answer to one poll.

    The usage cost is what the provider says it charged, in ticks: a
    ten-billionth of a dollar. It is never a float.

    ``provider_cost_in_usd_ticks`` keeps the figure of the provider
    beside the settled one, and ``cost_source`` says where the settled
    figure came from: ``provider`` when the provider told us, ``estimate``
    when it did not and the reservation was kept, and ``released`` when
    the money was given back.
    """

    state: JobState
    result: Mapping[str, Any] | None = None
    retry_after_s: float = 1.0
    error_code: str | None = None
    error_message: str | None = None
    usage_cost_ticks: int | None = None
    #: The figure the provider itself reported, in whole ticks.
    provider_cost_in_usd_ticks: int | None = None
    #: Where the settled figure came from.
    cost_source: str = "provider"
    #: The short code a provider named its refusal with. It is private:
    #: it is never in a job row or in the log. It is
    #: only written down in the refusal log of the operator, and only
    #: when the public result is ``connector_declined``.
    provider_refusal_code: str | None = None


@dataclass(frozen=True, slots=True)
class FetchResult:
    """The answer to a fetch: the files that were written, and their types."""

    files: tuple[Path, ...]
    mime_types: tuple[str, ...]
    result: Mapping[str, Any]


@runtime_checkable
class Connector(Protocol):
    """What every connector can do.

    Health is not a method here: it is part of ``ConnectorSpec`` and is
    captured in the public state the connector publishes.

    A connector may add an optional ``async def reattach(external_id, request,
    artifact_dir)`` method. The runner calls it when a durable in-flight job is
    picked up after a restart, before the next poll. This lets a connector
    rebuild transient polling state from the provider id and the stored
    request, and it is told again where the folder of the job is.

    A connector may also add an optional ``async def quote(request, context)``
    method. The runner asks it, before a job is reserved, what the job will
    cost. A connector without the method leaves the estimate to the formula of
    the registry. A connector that has the method and answers ``None``
    declares no price, and the formula of the registry is used then. A
    connector that has the method and fails is a failure of the job: the
    job is refused before any money is reserved, because a stale lower
    estimate may never stand in for the price of today.

    A connector may also add an optional ``async def finalize(external_id)``
    method. The runner calls it after a job has stored its artifacts and
    completed, so that a connector which keeps copies of its own output can
    delete them. A connector without the method is left alone.

    A connector may also add an optional ``def release_job(job_id)``. The
    runner calls it once whatever way a job ended (completed, failed or
    cancelled), so that a connector can remove what it put on its own
    machine for that job. It must be quick and must not raise.
    """

    @property
    def spec(self) -> "ConnectorSpec":  # noqa: F821 - defined in studio_mac.registry
        ...

    async def submit(self, context: SubmitContext) -> SubmitResult:
        ...

    async def poll(self, external_id: str) -> PollResult:
        ...

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        ...

    async def cancel(self, external_id: str) -> None:
        ...


def provider_refused(document: Mapping[str, Any] | None) -> bool:
    """Whether the provider declined the job.

    The provider says so in the body: a refusal of its own, or a reason
    that names safety or policy. The words of the prompt are never read,
    and the words of the answer are never shown: a provider may repeat
    the prompt in the body of a refusal.
    """

    if not isinstance(document, Mapping):
        return False
    refusal = document.get("refusal")
    if isinstance(refusal, str) and refusal.strip():
        return True
    error = document.get("error")
    words = ""
    if isinstance(error, Mapping):
        for key in ("code", "type", "reason"):
            value = error.get(key)
            if isinstance(value, str):
                words += " " + value.lower()
    elif isinstance(error, str):
        words = error.lower()
    return any(
        word in words
        for word in ("refus", "safety", "policy", "moderation", "not allowed")
    )


#: The fields a provider may name its refusal in. Nothing else is read.
REFUSAL_FIELDS: tuple[str, ...] = ("code", "type", "reason", "finish_reason")

#: What a refusal code may look like: a short word, a number, a dot, a
#: dash, a colon or an underscore. A sentence is not a code, and a
#: sentence may carry the prompt back.
_REFUSAL_CODE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")


def refusal_code_of(document: Mapping[str, Any] | None) -> str | None:
    """The short code a provider named its refusal with, when it did.

    Only the fields of :data:`REFUSAL_FIELDS` are read, and only a value
    that reads like a code is kept. A provider that answers with a
    sentence, or with the prompt itself, is answered with nothing: the
    refusal log holds a code and never a text.
    """

    if not isinstance(document, Mapping):
        return None
    error = document.get("error")
    sources: list[Mapping[str, Any]] = []
    if isinstance(error, Mapping):
        sources.append(error)
    sources.append(document)
    for source in sources:
        for field in REFUSAL_FIELDS:
            value = source.get(field)
            if not isinstance(value, str):
                continue
            text = value.strip()
            if _REFUSAL_CODE.match(text):
                return text
    return None


#: The states of a connector, from the best to the worst.
_HEALTH_ORDER: tuple[str, ...] = ("active", "not_set_up", "disabled", "down")


def provider_error(
    status: int,
    document: Mapping[str, Any] | None,
    error_map: Mapping[str, Any] | None = None,
    settled_ticks: int | None = None,
) -> StudioMacError:
    """The error an answer of a provider deserves.

    A key that was refused, a service that is too busy, a job the
    service declined: each one says what happened, and none of them says
    what the prompt was.

    A definition may say what a status of its provider means. The words
    are then the words of this studio: the answer of the provider is
    never shown, and never stored.

    ``settled_ticks`` is what the provider charged, in ticks, when a
    request that was sent failed. It is the only thing of the answer
    that is kept.

    A refusal keeps one more thing, and it is private: the short code
    the provider named. It is never in the body of the error; it is only
    ever written down in the refusal log of the operator.
    """

    refusal = refusal_code_of(document)
    mapped = (error_map or {}).get(str(status))
    if mapped is not None:
        message = mapped.message or friendly_message(mapped.code)
        return StudioMacError(
            mapped.code,
            message,
            status=status,
            settled_cost_ticks=settled_ticks,
            public=True,
            provider_refusal_code=(
                refusal if mapped.code == "connector_declined" else None
            ),
        )
    if status in (401, 403):
        return StudioMacError(
            "connector_unauthorized",
            friendly_message("connector_unauthorized"),
            status=502,
            settled_cost_ticks=settled_ticks,
        )
    if status == 429:
        return StudioMacError(
            "connector_busy",
            friendly_message("connector_busy"),
            status=429,
            settled_cost_ticks=settled_ticks,
        )
    if document is not None and provider_refused(document):
        return StudioMacError(
            "connector_declined",
            friendly_message("connector_declined"),
            status=422,
            settled_cost_ticks=settled_ticks,
            provider_refusal_code=refusal,
        )
    return StudioMacError(
        "connector_bad_response",
        friendly_message("connector_bad_response"),
        status=502,
        settled_cost_ticks=settled_ticks,
    )


class OperationRouterConnector:
    """One connector that is really several.

    A provider may be made of a picture part and of a clip part, each
    with its own code. They share one name, and the registry may hold
    only one connector under a name: this one holds the children and
    sends every job to the child that owns the operation.

    Two children may not own the same operation: the first one would
    silently take the jobs of the second.
    """

    def __init__(self, connectors: Sequence[Connector]) -> None:
        children = list(connectors)
        if not children:
            raise ValueError("a router needs at least one child")
        name = children[0].spec.id
        for child in children:
            if child.spec.id != name:
                raise ValueError("the children of a router share one name")
        self._children: tuple[Connector, ...] = tuple(children)
        #: Which child owns which job.
        self._routes: dict[str, Connector] = {}
        self._spec = _merged_spec(children)

    @property
    def spec(self) -> "ConnectorSpec":  # noqa: F821 - defined in studio_mac.registry
        return self._spec

    @property
    def children(self) -> tuple[Connector, ...]:
        """The connectors this one is made of."""

        return self._children

    def use_key(self, key: str | None) -> None:
        """Give the new key to every child that holds one."""

        for child in self._children:
            use = getattr(child, "use_key", None)
            if use is not None:
                use(key)
        self._spec = _merged_spec(self._children)

    def use_enabled(self, on: bool) -> None:
        """Give the Enabled switch to every child: a provider made of a
        picture part and a clip part (Grok) is switched on as one."""

        for child in self._children:
            use = getattr(child, "use_enabled", None)
            if use is not None:
                use(on)
        self._spec = _merged_spec(self._children)

    async def check_key(self) -> str | None:
        """The answer of the first child that can check its key."""

        for child in self._children:
            check = getattr(child, "check_key", None)
            if check is not None:
                return await check()
        return None

    # -- the work -----------------------------------------------------------

    async def submit(self, context: SubmitContext) -> SubmitResult:
        """Give the job to the child that owns the operation."""

        capability = _request_capability(context.request)
        if str(context.request.capability) != capability:
            context = dataclasses.replace(
                context,
                request=context.request.model_copy(update={"capability": capability}),
            )
        child = self._owner(capability)
        answer = await child.submit(context)
        self._routes[str(answer.external_id)] = child
        return answer

    async def poll(self, external_id: str) -> PollResult:
        """Ask the child that took the job how it is doing."""

        child = self._routes.get(external_id)
        if child is None:
            return PollResult(
                state=JobState.FAILED,
                error_code="internal_error",
                error_message=friendly_message("internal_error"),
            )
        return await child.poll(external_id)

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        """Take the result down through the child that took the job."""

        child = self._routes.get(external_id)
        if child is None:
            raise StudioMacError(
                "connector_bad_response",
                friendly_message("connector_bad_response"),
                status=502,
            )
        answer = await child.fetch(external_id, result, destination)
        self._routes.pop(external_id, None)
        return answer

    async def cancel(self, external_id: str) -> None:
        """Stop the job through the child that took it."""

        child = self._routes.pop(external_id, None)
        if child is None:
            return
        await child.cancel(external_id)

    def release_job(self, job_id: str) -> None:
        """Let every child clean up after a job that ended."""

        for child in self._children:
            release = getattr(child, "release_job", None)
            if callable(release):
                release(job_id)

    async def reattach(
        self,
        external_id: str,
        request: JobSubmitRequest,
        artifact_dir: Path | None = None,
    ) -> None:
        """Find the child of a job that was taken before the Mac started."""

        capability = _request_capability(request)
        if str(request.capability) != capability:
            request = request.model_copy(update={"capability": capability})
        try:
            child = self._owner(capability)
        except StudioMacError:
            return
        self._routes[external_id] = child
        reattach = getattr(child, "reattach", None)
        if callable(reattach):
            await reattach(external_id, request, artifact_dir)

    async def quote(
        self, request: JobSubmitRequest, context: SubmitContext
    ) -> int | None:
        """Ask the child that owns the operation what the job will cost.

        None when no child of this service has a price to give.
        """

        capability = _request_capability(request)
        try:
            child = self._owner(capability)
        except StudioMacError:
            return None
        quote = getattr(child, "quote", None)
        if not callable(quote):
            return None
        answer = await quote(request, context)
        if answer is None:
            return None
        return int(answer)

    # -- the routing --------------------------------------------------------

    def _owner(self, capability: Any) -> Connector:
        """The child that owns an operation."""

        name = str(capability)
        for child in self._children:
            for capability_spec in child.spec.capabilities:
                if capability_spec.id == name:
                    return child
                operation = capability_spec.operation
                operation_name = getattr(operation, "value", str(operation))
                if operation is not None and operation_name == name:
                    return child
        raise StudioMacError(
            "unsupported_capability",
            friendly_message("unsupported_capability"),
            status=422,
            field="capability",
        )


def _merged_spec(children: Sequence[Connector]):
    """The one state of the children, held together.

    The children are ready when all of them are, they are on when all
    of them are on, and the health of the whole is the health of the
    worst child.
    """

    first = children[0].spec
    capabilities: list[Any] = []
    owners: dict[str, str] = {}
    for child in children:
        for capability in child.spec.capabilities:
            operation = capability.operation
            key = str(getattr(operation, "value", operation) or capability.id)
            if key in owners:
                raise ValueError(
                    f"two children of {first.id} own the operation {key}"
                )
            owners[key] = child.spec.id
            capabilities.append(capability)
    health = first.health
    for child in children:
        if _HEALTH_ORDER.index(str(child.spec.health)) > _HEALTH_ORDER.index(str(health)):
            health = child.spec.health
    reason = None
    for child in children:
        if child.spec.health_reason:
            reason = child.spec.health_reason
            break
    return dataclasses.replace(
        first,
        capabilities=tuple(capabilities),
        configured=all(child.spec.configured for child in children),
        enabled=all(child.spec.enabled for child in children),
        key_present=any(child.spec.key_present for child in children),
        # The runner sees the provider as one connector. Preserve the
        # largest provider-wide lane declared by any of its children so
        # a declarative video lane is not narrowed by an older image lane.
        concurrency=max(child.spec.concurrency for child in children),
        health=health,
        health_reason=reason,
    )


def _request_capability(request: JobSubmitRequest) -> str:
    """The canonical operation of a request, including durable old jobs."""

    name = str(request.capability)
    if name == "image_generation":
        return "edit" if request.inputs or request.references else "t2i"
    if name == "video_generation":
        return "i2v" if request.inputs or request.references else "t2v"
    return name
