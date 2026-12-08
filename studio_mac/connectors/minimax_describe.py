"""The cloud description service: one picture, one question.

The Mac has no local vision model, so the picture goes to the cloud service
instead - and only after the operator agreed that it may leave the Mac.

The chosen provider, model, endpoint, request dialect and answer reader are
the same ones the Advisor uses. This connector owns only Describe's fixed
question, small picture and finished words.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

import httpx

from studio_mac import advisor
from studio_mac import custom_chat
from studio_mac import provider_models
from studio_mac.config import (
    RUNTIME_FIELDS_BY_SERVICE,
    Settings,
    read_runtime_values,
    runtime_env_path,
)
from studio_mac.connectors.base import (
    FetchResult,
    PollResult,
    SubmitContext,
    SubmitResult,
)
from studio_mac.describe import (  # response_text is re-exported for import
    plan_from_picture,
    response_text,
)
from studio_mac.errors import friendly_message
from studio_mac.models import (
    ConnectorKind,
    ConnectorState,
    JobState,
    MediaType,
    PrivacyClass,
)
from studio_mac.registry import CapabilitySpec, ConnectorSpec


class MiniMaxDescribeConnector:
    """The cloud description service."""

    #: The most the model may answer.
    MAX_TOKENS = 1024

    def __init__(
        self,
        *,
        settings: Settings,
        client: httpx.AsyncClient,
        api_key: Any = None,
        endpoint: str | None = None,
        model: str | None = None,
        timeout_s: float | None = None,
        enabled: bool = True,
        preferences_provider: Callable[[], Any] | None = None,
        allowed_services: Iterable[str] | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        # These three arguments are accepted for compatibility with older
        # construction code. The provider table and Describe preference are
        # now the only authority for endpoint, key and model.
        del api_key, endpoint, model
        self._enabled = bool(enabled)
        self._timeout_s = float(timeout_s) if timeout_s else 1800.0
        self._preferences_provider = preferences_provider
        # The services this Mac has, when it has an edition. A provider of
        # a service that is not among them is never used.
        self._allowed_services = allowed_services
        self._descriptions: dict[str, str] = {}

    # -- the public state ---------------------------------------------------

    @property
    def spec(self) -> ConnectorSpec:
        chosen, model = self._choice()
        return _describe_spec(
            chosen,
            self._key_present(chosen),
            self._enabled,
            self._timeout_s,
            engine_name=self._engine_name(chosen, model),
        )

    def _engine_name(self, provider: advisor.Provider, model: str) -> str:
        """The engine as Describe's gear notice names it.

        The provider's label, and the model's label after a dot when the
        provider shows more than one model: the same words as "Describe
        with ..." on the Describe screen.
        """

        preferences = self._preferences_provider() if self._preferences_provider else None
        visible = provider_models.visible_chat_map(
            provider_models.service_models_map(preferences)
        )
        models = advisor.visible_models(provider, visible)
        chosen = [item for item in models if item.id == model]
        if len(models) > 1 and chosen:
            return f"{provider.label} · {chosen[0].label}"
        return provider.label

    def use_key(self, key: str | None) -> None:
        """A saved key is already in the environment and is read at call time."""

        del key

    def _choice(self) -> tuple[advisor.Provider, str]:
        """Describe's effective provider and curated model."""

        preferences = self._preferences_provider() if self._preferences_provider else None
        return describe_choice(
            preferences, self._enabled_services(), self._allowed_services
        )

    def _enabled_services(self) -> dict[str, bool] | None:
        path = runtime_env_path(self._settings.data_root)
        if not path.is_file():
            return None
        values = read_runtime_values(path)
        return {
            service_id: values[field.name] == "1"
            for service_id, fields in RUNTIME_FIELDS_BY_SERVICE.items()
            if (field := fields.get("enabled")) is not None
        }

    @staticmethod
    def _key_present(provider: advisor.Provider) -> bool:
        """Whether the service may be used at all - never what a key is.

        The custom service asks for no key: it needs an address and its
        models, and then it works.
        """

        if provider.id == advisor.CUSTOM_PROVIDER_ID:
            return bool(provider.endpoint) and bool(provider.models)
        return bool(advisor.api_key(provider.id))

    # -- the submit ---------------------------------------------------------

    async def submit(self, context: SubmitContext) -> SubmitResult:
        """Ask the service to describe the picture."""

        chosen, model = self._choice()
        preferences = self._preferences_provider() if self._preferences_provider else None
        plan = plan_from_picture(
            context.artifact_dir, getattr(context.request, "describe_direction", None),
            getattr(preferences, "prompt_overrides", None),
        )
        text = await advisor.call_model(
            client=self._client,
            provider=chosen,
            model=model,
            system_prompt=None,
            content=advisor.build_prompt_content(
                chosen, plan.prompt, (plan.image_bytes,)
            ),
            max_tokens=self.MAX_TOKENS,
            timeout_s=self._timeout_s,
            missing_code="connector_not_configured",
            missing_message=friendly_message("connector_not_configured"),
        )
        self._descriptions[context.job_id] = text
        return SubmitResult(external_id=context.job_id)

    # -- the poll -----------------------------------------------------------

    async def poll(self, external_id: str) -> PollResult:
        """The answer is already here: the service answered in one go."""

        text = self._descriptions.get(external_id)
        if not text:
            return PollResult(
                state=JobState.FAILED,
                error_code="internal_error",
                error_message=friendly_message("internal_error"),
            )
        return PollResult(state=JobState.COMPLETED, result={"description": text})

    # -- the fetch ----------------------------------------------------------

    async def fetch(
        self, external_id: str, result: Mapping[str, Any], destination: Path
    ) -> FetchResult:
        """A description is words, not a picture: no file is written."""

        self._descriptions.pop(external_id, None)
        return FetchResult(files=(), mime_types=(), result=dict(result or {}))

    # -- the cancel ---------------------------------------------------------

    async def cancel(self, external_id: str) -> None:
        """Nothing runs at the service: there is nothing to cancel."""

        self._descriptions.pop(external_id, None)


def _describe_spec(
    provider: advisor.Provider,
    key_present: bool,
    enabled: bool,
    timeout_s: float,
    engine_name: str | None = None,
) -> ConnectorSpec:
    """The public state of the description service."""

    configured = bool(key_present) and bool(enabled)
    return ConnectorSpec(
        id="minimax_describe",
        label=f"Describe with {engine_name or provider.label}",
        kind=ConnectorKind.API,
        privacy_class=PrivacyClass.OFFBOX_DESCRIPTION,
        capabilities=(
            CapabilitySpec(
                id="describe",
                media_type=MediaType.IMAGE,
                min_refs=1,
                max_refs=1,
                engines=(),
            ),
        ),
        configured=configured,
        enabled=configured,
        key_present=key_present,
        concurrency=1,
        poll_timeout_s=timeout_s,
        cost_hint=f"{provider.short} usage may be billed",
        latency_hint="Usually under two minutes",
        health=ConnectorState.ACTIVE if configured else ConnectorState.NOT_SET_UP,
        health_reason=(None if configured else _not_ready_reason(provider)),
    )


def _not_ready_reason(provider: advisor.Provider) -> str:
    """Why the description service is not ready to work.

    It says what is missing and never anything about a key: the key
    itself is never in a word of this product.
    """

    if provider.id == advisor.CUSTOM_PROVIDER_ID:
        return "The custom service has no address or no model yet."
    return f"{provider.short} key is not set."


# --------------------------------------------------------------------------
# the choice of Describe, for anyone who asks
# --------------------------------------------------------------------------


def describe_choice(
    preferences: Any,
    enabled_services: Mapping[str, bool] | None = None,
    allowed_services: Iterable[str] | None = None,
) -> tuple[advisor.Provider, str]:
    """Describe's effective provider and curated model.

    A model the operator has hidden is not used: the first model of the
    provider that is still shown takes its place. The custom service
    carries its own address and its own models, and they travel with it.

    An edition says which services this Mac has. A provider of a service
    that is not among them is never used: not as the saved provider, not
    as a candidate and not as the last answer. None means there is no
    edition: every provider is allowed and nothing is filtered.
    """

    choice = getattr(preferences, "describe", None)
    visible = provider_models.visible_chat_map(
        provider_models.service_models_map(preferences)
    )
    return advisor.effective_choice(
        getattr(choice, "provider", None),
        getattr(choice, "model", ""),
        visible,
        custom_chat.chat_of(preferences),
        enabled_services,
        allowed_services,
    )
