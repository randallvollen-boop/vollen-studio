"""The application: assembly, lifespan, static files and error mapping.

The product is assembled here and nowhere else. The connectors are the
modules of this package, and they are built by name: a connector that is
not installed is not published, and one that is broken is said so in the
log before the product refuses to start without it.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Mapping, Sequence

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import SecretStr
from starlette.exceptions import HTTPException as StarletteHTTPException

from studio_mac import __version__, advisor, editions, host, key_services, keystore
from studio_mac.api import about as about_api
from studio_mac.api import advisor as advisor_api
from studio_mac.api import agent as agent_api
from studio_mac.api import assets as assets_api
from studio_mac.api import bootstrap as bootstrap_api
from studio_mac.api import cards as cards_api
from studio_mac.api import comfy_outputs as comfy_outputs_api
from studio_mac.api import covers as covers_api
from studio_mac.api import estimates as estimates_api
from studio_mac.api import preferences as preferences_api
from studio_mac.api import prompts as prompts_api
from studio_mac.api import guide as guide_api
from studio_mac.api import import_thumbs as import_thumbs_api
from studio_mac.api import jobs as jobs_api
from studio_mac.api import libraries as libraries_api
from studio_mac.api import loras as loras_api
from studio_mac.api import pose_cards as pose_cards_api
from studio_mac.api import pose_maker as pose_maker_api
from studio_mac.api import presets as presets_api
from studio_mac.api import recipes as recipes_api
from studio_mac.api import providers as providers_api
from studio_mac.api import security as security_api
from studio_mac.api import service_keys as service_keys_api
from studio_mac.api import settings as settings_api
from studio_mac.api import spend as spend_api
from studio_mac.api import title_card as title_card_api
from studio_mac.api import tools as tools_api
from studio_mac.api import videos as videos_api
from studio_mac.config import Settings, runtime_env_path, stale_pointer
from studio_mac.connectors.base import Connector, OperationRouterConnector
from studio_mac.connectors.browser_upscale import BrowserUpscaleConnector
from studio_mac.connectors.declarative_http import DeclarativeHttpConnector
from studio_mac.connectors.gemini_image import GeminiImageConnector
from studio_mac.connectors.local_comfy import LocalComfyConnector
from studio_mac.connectors.local_ffmpeg import maybe_ffmpeg_connector
from studio_mac.connectors.local_voice import maybe_voice_connector
from studio_mac.connectors.meta_muse import MetaMuseConnector
from studio_mac.connectors.minimax_describe import MiniMaxDescribeConnector
from studio_mac.connectors.minimax_image import MiniMaxImageConnector
from studio_mac.connectors.seedance import SeedanceConnector
from studio_mac.connectors.xai_grok import XaiGrokConnector
from studio_mac.covers import CoverRunner, CoverRunsRepository, build_kinds
from studio_mac.db import connect, migrate
from studio_mac.editions import Edition, load_edition
from studio_mac.errors import StudioMacError, sanitize_exception
from studio_mac.families import families
from studio_mac.logging_setup import get_logger, setup_error_logging
from studio_mac.loras import LoraRepository
from studio_mac.models import (
    AssetKind,
    ConnectorState,
    ErrorBody,
    RecipeCard,
    RecipeCreate,
    validate_recipe,
)
from studio_mac.outcomes import load_outcomes
from studio_mac.providers import (
    load_custom_definitions,
    load_shipped_definitions,
    validate_definitions,
)
from studio_mac.providers.schema import ProviderDefinition
from studio_mac.registry import (
    ConnectorRegistry,
    ConnectorSpec,
    outcome_capability_ids,
)
from studio_mac.repositories import (
    ArtifactsRepository,
    AssetsRepository,
    CostLedgerRepository,
    JobsRepository,
    PresetsRepository,
    ProviderRequestsRepository,
    RecipesRepository,
)
from studio_mac.runner import JobRunner
from studio_mac.recipe_driver import RecipeDriver
from studio_mac.videos import ReferenceVideosRepository

LOGGER = get_logger("studio_mac.app")

PACKAGE_DIR = Path(__file__).resolve().parent
WEB_DIR = PACKAGE_DIR / "web"
VENDOR_DIR = PACKAGE_DIR / "vendor"

#: The model manifest the browser upscaler needs.
MODEL_MANIFEST = VENDOR_DIR / "browser-models-manifest.json"

#: The settings field each service's key belongs to.
KEY_FIELD_BY_SERVICE: dict[str, str] = {
    "local_comfy": "comfy_auth_token",
    "minimax_describe": "minimax_api_key",
    "minimax_image": "minimax_image_api_key",
    "gemini_image": "gemini_api_key",
    "meta_muse": "meta_muse_api_key",
    "seedance": "seedance_api_key",
    "xai_grok": "xai_api_key",
}

#: The setting that says how long a built-in provider may take. A
#: provider that is described by data has its own patience in its
#: definition, and a built-in one keeps the setting of the screen.
DECLARATIVE_TIMEOUT_FIELD: dict[str, str] = {
    "xai_grok": "xai_grok_timeout_s",
}

#: The switch of a provider that is described by data. A provider with
#: a switch of its own is off until the operator says otherwise, and it
#: needs a key as well: the switch and the key are two things.
DECLARATIVE_ENABLED_FIELD: dict[str, str] = {
    "venice": "venice_enabled",
    "openai": "openai_enabled",
}


async def _with_stored_keys(resolved: Settings) -> Settings:
    """The keys of this machine, when the environment does not carry them.

    On a Mac the start script reads the keychain into the environment
    before the product starts, and nothing is read here. On Windows the
    Credential Manager is read instead: connector keys go into the
    settings, and curated Advisor/Describe keys go into this process's
    environment because that shared provider code reads them there. A
    key is never printed or logged.

    The services that carry a key and have no connector of their own
    have no setting to fill either. Their key goes into the environment
    as well, so that the code which may use it later finds it there.
    """

    if host.is_macos():
        return resolved
    changes: dict[str, Any] = {}
    advisor_accounts = {provider.key_env for provider in advisor.PROVIDERS.values()}
    for service_id, account in keystore.ACCOUNTS.items():
        field = KEY_FIELD_BY_SERVICE.get(service_id)
        setting_missing = field is not None and getattr(resolved, field, None) is None
        advisor_missing = account in advisor_accounts and account not in os.environ
        placeholder_missing = (
            field is None
            and service_id in key_services.KEY_ONLY_SERVICE_IDS
            and account not in os.environ
        )
        if not setting_missing and not advisor_missing and not placeholder_missing:
            continue
        try:
            value = await keystore.read_key(account)
        except keystore.KeystoreError:
            continue
        if value:
            if setting_missing:
                changes[field] = SecretStr(value)
            # Advisor and Describe read their curated provider keys at
            # call time. On Windows those keys came from Credential
            # Manager rather than the launch environment.
            if advisor_missing or placeholder_missing:
                os.environ[account] = value
    if not changes:
        return resolved
    return dataclasses.replace(resolved, **changes)


def _workflow_templates() -> dict[str, dict[str, Any]]:
    """The workflow template of every model family, by the family it serves.

    Every family names its own template, and the template is only here
    when it is in this checkout: a family whose template is missing is
    still shown, and it says that it is not set up.
    """

    templates: dict[str, dict[str, Any]] = {}
    for family in families():
        if family.placeholder or not family.template_name:
            continue
        path = VENDOR_DIR / family.template_name
        if not path.is_file():
            continue
        templates[family.id] = json.loads(path.read_text(encoding="utf-8"))
    return templates


def _factories(
    settings: Settings | None,
    client: httpx.AsyncClient | None,
    preferences_provider: Callable[[], Any] | None,
    lora_lookup: Callable[[str], Any] | None,
    *,
    allowed_services: frozenset[str] | None = None,
) -> dict[str, Callable[[], Connector]]:
    """The factory of every service this product may construct.

    Every connector is a module of this package. There is no plugin to
    look for and no signature to guess: the class is named here, and the
    arguments are the ones its own signature takes.

    The factories are not called here. They are called by the plan that
    builds the connectors, and only for the services this Mac has:
    that is why the names of them may be read without a settings and
    without a client.

    The services of an edition are given to the connectors that ask the
    cloud: a provider of a service the edition does not have is never
    used.
    """

    return {
        "local_comfy": lambda: LocalComfyConnector(
            settings=settings,
            client=client,
            workflow_templates=_workflow_templates(),
            preferences_provider=preferences_provider,
            lora_lookup=lora_lookup,
        ),
        "minimax_describe": lambda: MiniMaxDescribeConnector(
            settings=settings,
            client=client,
            timeout_s=settings.minimax_describe_timeout_s,
            enabled=settings.minimax_describe_enabled,
            preferences_provider=preferences_provider,
            allowed_services=allowed_services,
        ),
        "minimax_image": lambda: MiniMaxImageConnector(
            settings=settings,
            client=client,
            api_key=settings.minimax_image_api_key,
            endpoint=settings.minimax_image_url,
            model=settings.minimax_image_model,
            timeout_s=settings.minimax_image_timeout_s,
            enabled=settings.minimax_image_enabled,
        ),
        "gemini_image": lambda: GeminiImageConnector(
            settings=settings,
            client=client,
            api_key=settings.gemini_api_key,
            endpoint=settings.gemini_image_url,
            model=settings.gemini_image_model,
            timeout_s=settings.gemini_image_timeout_s,
            enabled=settings.gemini_image_enabled,
        ),
        "meta_muse": lambda: MetaMuseConnector(
            settings=settings,
            client=client,
            api_key=settings.meta_muse_api_key,
            base_url=settings.meta_muse_url,
            model=settings.meta_muse_model,
            timeout_s=settings.meta_muse_timeout_s,
            enabled=settings.meta_muse_enabled,
        ),
        "seedance": lambda: SeedanceConnector(
            settings=settings,
            client=client,
            api_key=settings.seedance_api_key,
            endpoint=settings.seedance_url,
            model=settings.seedance_model,
            timeout_s=settings.seedance_timeout_s,
            enabled=settings.seedance_enabled,
        ),
        "xai_grok": lambda: XaiGrokConnector(
            settings=settings,
            client=client,
            api_key=settings.xai_api_key,
            base_url=settings.xai_grok_url,
            model=settings.xai_grok_model,
            timeout_s=settings.xai_grok_timeout_s,
            enabled=settings.xai_grok_enabled,
        ),
        "browser_upscale": lambda: BrowserUpscaleConnector(settings=settings),
        "local_ffmpeg": lambda: maybe_ffmpeg_connector(settings),
        # Clean voice is here even when its isolator venv is not: ffmpeg
        # can still return just the soundtrack of a video.
        "local_voice": lambda: maybe_voice_connector(settings),
    }


def connector_service_ids() -> frozenset[str]:
    """The names of the services this product may construct.

    They are the names of the factories: every service the product
    knows about, whether or not this Mac builds it now. The clip tools
    are one of them while this Mac has no ffmpeg.
    """

    return frozenset(_factories(None, None, None, None))


def _connector_plan(
    settings: Settings,
    client: httpx.AsyncClient,
    preferences_provider: Callable[[], Any] | None = None,
    lora_lookup: Callable[[str], Any] | None = None,
    *,
    edition: Edition | None = None,
) -> tuple[tuple[str, Callable[[], Connector]], ...]:
    """The connectors this product builds on this Mac.

    Every connector is a module of this package. There is no plugin to
    look for and no signature to guess: the class is named here, and the
    arguments are the ones its own signature takes.

    The plan says which of the services this Mac builds: the clip tools
    of this Mac only while it has ffmpeg. An edition says which of them
    may be built at all, and the factory of a service that is not among
    them is never called.
    """

    factories = _factories(
        settings,
        client,
        preferences_provider,
        lora_lookup,
        allowed_services=editions.allowed_services(edition),
    )
    plan: list[tuple[str, Callable[[], Connector]]] = []
    for name, factory in factories.items():
        if edition is not None and not edition.allows_service(name):
            continue
        if name == "local_ffmpeg":
            # The clip tools of this Mac - a join and a trim - are here
            # only when it has ffmpeg. The studio never shows a tool it
            # cannot run.
            clip_tools = maybe_ffmpeg_connector(settings)
            if clip_tools is None:
                continue
            factory = lambda tools=clip_tools: tools
        plan.append((name, factory))
    return tuple(plan)


def build_connectors(
    settings: Settings,
    client: httpx.AsyncClient,
    preferences_provider: Callable[[], Any] | None = None,
    lora_lookup: Callable[[str], Any] | None = None,
    *,
    definitions: Sequence[ProviderDefinition] = (),
    custom_ids: frozenset[str] = frozenset(),
    secrets: Mapping[str, str] | None = None,
    edition: Edition | None = None,
) -> list[Connector]:
    """Build the connectors of this product.

    A connector that cannot be built is a broken product: the line that
    names it and says why is written to the log, and the product does not
    start without it. A connector that is simply not set up is not
    broken: it is published as it is, and the screen says so.

    An edition says which services this Mac has. The factory of a
    service that is not among them is never called, and a provider that
    is described by data and is not among them is never built out of.
    """

    built: list[Connector] = []
    for name, factory in _connector_plan(
        settings,
        client,
        preferences_provider,
        lora_lookup,
        edition=edition,
    ):
        try:
            built.append(factory())
        except Exception as exc:  # noqa: BLE001 - the reason is in the line below
            LOGGER.error(
                "the connector %s could not be built: %s", name, sanitize_exception(exc)
            )
            raise
    for definition in definitions:
        if edition is not None and not edition.allows_service(definition.id):
            continue
        built.append(
            _declarative_connector(
                settings, definition, client, secrets, custom_ids, preferences_provider
            )
        )
    return _group_by_provider(built)


def _declarative_connector(
    settings: Settings,
    definition: ProviderDefinition,
    client: httpx.AsyncClient,
    secrets: Mapping[str, str] | None,
    custom_ids: frozenset[str],
    preferences_provider: Callable[[], Any] | None = None,
) -> Connector:
    """The connector of one provider that is described by data."""

    field = DECLARATIVE_TIMEOUT_FIELD.get(definition.id)
    if field:
        try:
            patience = float(getattr(settings, field, 0) or 0)
        except (TypeError, ValueError):
            patience = 0.0
        if patience >= 1:
            definition = definition.model_copy(
                update={"timeout_s": min(patience, 1800.0)}
            )
    switch = DECLARATIVE_ENABLED_FIELD.get(definition.id)
    if switch:
        definition = definition.model_copy(
            update={"enabled": bool(getattr(settings, switch, False))}
        )
    return DeclarativeHttpConnector(
        definition=definition,
        client=client,
        api_key=(secrets or {}).get(definition.id),
        custom=definition.id in custom_ids,
        prompt_overrides_provider=(
            lambda: getattr(preferences_provider(), "prompt_overrides", {})
        ) if preferences_provider else None,
    )


def _group_by_provider(connectors: Sequence[Connector]) -> list[Connector]:
    """The children of one name, held together by the router.

    A provider may be made of a picture part and of a clip part. They
    share one name, and the registry may hold only one connector under a
    name: the router holds the children and sends every job to the one
    that owns the operation.
    """

    groups: dict[str, list[Connector]] = {}
    order: list[str] = []
    for connector in connectors:
        name = connector.spec.id
        if name not in groups:
            groups[name] = []
            order.append(name)
        groups[name].append(connector)
    built: list[Connector] = []
    for name in order:
        children = groups[name]
        if len(children) == 1:
            built.append(children[0])
            continue
        try:
            built.append(OperationRouterConnector(children))
        except ValueError as exc:
            LOGGER.error(
                "the connectors of %s may not be held together: %s", name, exc
            )
            raise
    return built


def load_definitions(
    data_root: Path,
) -> tuple[tuple[ProviderDefinition, ...], tuple[ProviderDefinition, ...]]:
    """The providers of this Mac: the shipped ones and the custom ones.

    Any invalid stored or shipped definition stops startup before connector
    construction. Silently omitting a bad definition could change where an
    operation or a key is routed.
    """

    shipped = load_shipped_definitions()
    custom = load_custom_definitions(data_root)
    validate_definitions(shipped, custom)
    return shipped, custom


async def definition_secrets(
    definitions: Sequence[ProviderDefinition],
) -> dict[str, str]:
    """The keys of the providers, read out of the keystore.

    The key goes straight to the connector that uses it: it is never
    written down, never put in the settings and never logged.
    """

    found: dict[str, str] = {}
    for definition in definitions:
        try:
            value = await keystore.read_key(definition.key_account)
        except keystore.KeystoreError:
            continue
        if value:
            found[definition.id] = value
    return found


def _manifest_allows(target: Path, root: Path) -> bool:
    """Whether the model manifest names this file."""

    # The product manifest matches the browser code, even if an old copy
    # remains beside the installed weights.
    manifest = MODEL_MANIFEST
    if not manifest.is_file():
        return False
    try:
        document = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    try:
        relative = target.relative_to(root).as_posix()
    except ValueError:
        return False
    entries = document.get("models", []) + document.get("runtimes", [])
    return any(entry.get("path") == relative for entry in entries)


def _add_static(app: FastAPI) -> None:
    """Serve the interface and the model files this Mac owns."""

    if WEB_DIR.is_dir():
        app.mount("/web", StaticFiles(directory=str(WEB_DIR)), name="web")

    @app.middleware("http")
    async def revalidate_interface(request: Request, call_next):
        # The phone must ask before reusing a cached screen file: without
        # this, Safari guesses a lifetime and can keep running a stale copy
        # after an update. Unchanged files still come back as a cheap 304.
        response = await call_next(request)
        path = request.url.path
        if path == "/" or path.startswith(("/web/", "/guide/")):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/", include_in_schema=False)
    async def index() -> Response:
        page = WEB_DIR / "index.html"
        if page.is_file():
            return FileResponse(page, media_type="text/html")
        return HTMLResponse(
            "<!doctype html><title>Vollen Studio</title>"
            "<p>The Vollen Studio interface is not installed on " +
            host.device_phrase() + ".</p>",
            status_code=200,
        )

    @app.get("/models/manifest.json", include_in_schema=False)
    async def models_manifest(request: Request) -> Response:
        if MODEL_MANIFEST.is_file():
            return FileResponse(MODEL_MANIFEST, media_type="application/json")
        raise StudioMacError(
            "not_found",
            f"There is no model manifest on {host.device_phrase()}.",
            status=404,
        )

    @app.get("/models/{path:path}", include_in_schema=False)
    async def model_file(path: str, request: Request) -> Response:
        settings = request.app.state.settings
        root = settings.models_root.resolve()
        target = (root / path).resolve()
        if not str(target).startswith(str(root) + os.sep):
            raise StudioMacError(
                "not_found",
                f"There is no such model on {host.device_phrase()}.",
                status=404,
            )
        if not target.is_file() or not _manifest_allows(target, root):
            raise StudioMacError(
                "not_found",
                f"There is no such model on {host.device_phrase()}.",
                status=404,
            )
        return FileResponse(target)


def _add_exception_handlers(app: FastAPI) -> None:
    """Every failure leaves as the one error shape."""

    @app.exception_handler(StudioMacError)
    async def studio_mac_error(request: Request, exc: StudioMacError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content=exc.body().model_dump())

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        code = "invalid_request"
        for error in exc.errors():
            names = [str(part) for part in (error.get("loc") or ())]
            if "seed" in names:
                code = "invalid_seed"
                break
            if "references" in names:
                code = "reference_count"
                break
        if (request.method == "POST" and request.url.path == "/api/jobs"
                and isinstance(exc.body, dict) and not exc.body.get("lead_loras")):
            jobs_api.record_submit_failure(request.app, exc.body, StudioMacError(
                code, "That request was not valid.", status=422,
            ))
        return JSONResponse(
            status_code=422,
            content=ErrorBody(
                code=code, message="That request was not valid."
            ).model_dump(),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        codes = {
            400: "invalid_request",
            404: "not_found",
            405: "invalid_request",
            413: "payload_too_large",
            415: "unsupported_media_type",
        }
        code = codes.get(exc.status_code, "internal_error")
        detail = exc.detail if isinstance(exc.detail, str) else ""
        message = detail or {
            404: "That was not found.",
            405: "That request is not allowed here.",
        }.get(exc.status_code, "That request could not be answered.")
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorBody(code=code, message=message).model_dump(),
        )

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        LOGGER.error("unhandled error: %s", sanitize_exception(exc))
        return JSONResponse(
            status_code=500,
            content=ErrorBody(
                code="internal_error", message="Something went wrong on this Mac."
            ).model_dump(),
        )



#: How often a service that is down is asked again.
RECHECK_DOWN_S = 60.0


async def recheck_down_services(registry: Any, connectors: Sequence[Any]) -> None:
    """Ask every service that is down again, once a minute.

    A service is otherwise only checked when Studio starts or when the
    operator presses Check again: a picture service that was busy or
    restarting at that moment stayed "down" until Studio was restarted.
    """

    while True:
        await asyncio.sleep(RECHECK_DOWN_S)
        for connector in connectors:
            probe = getattr(connector, "probe", None)
            if not callable(probe):
                continue
            try:
                connector_id = connector.spec().id
                if registry.spec(connector_id).health != ConnectorState.DOWN:
                    continue
                outcome = await probe()
                if isinstance(outcome, ConnectorSpec):
                    registry.replace_spec(outcome.id, outcome)
            except Exception as exc:  # noqa: BLE001 - a failed check is a state, not a crash
                LOGGER.warning("a service could not be checked again: %s", sanitize_exception(exc))

def create_app(
    *,
    settings: Settings | None = None,
    connectors: Sequence[Connector] | None = None,
    seed_pose_sheets: bool | None = None,
) -> FastAPI:
    """Build the application.

    ``settings`` and ``connectors`` are what tests and embedding applications
    hand in; without them the product reads the environment and builds the
    connectors that are installed. Shipped pose sheets follow the product by
    default. An isolated app with injected connectors opts in explicitly.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # The catalog of what the operator may ask for is read before
        # anything else is made: a catalog that is not exactly right is
        # never started with, and nothing is written before it is read.
        # The names it uses are the ones the product declares, so a
        # cloud-only studio is not refused over a capability it cannot
        # run.
        app.state.outcomes = load_outcomes(
            known_capabilities=outcome_capability_ids()
        )
        resolved = settings if settings is not None else Settings.from_env()
        if settings is None:
            resolved = await _with_stored_keys(resolved)
        # The edition of this Mac: the services and the screens it has.
        # It is read before anything is made, so that a file that is not
        # exactly right is never started with and nothing is written
        # before it is read.
        app.state.edition = load_edition(resolved.edition_path)
        resolved.ensure_directories()
        setup_error_logging(resolved)
        # The pointer that used to say where the settings file lives is not
        # read any more. One that is left over is said once, and ignored.
        pointer = stale_pointer(resolved.data_root)
        if pointer.exists():
            LOGGER.warning(
                "%s is no longer read: the settings file is %s",
                pointer,
                runtime_env_path(resolved.data_root),
            )
        conn = connect(resolved)
        migrate(conn)
        # The operator's own LoRAs: the rows that say which file each one
        # is. The files live in ComfyUI's own folder.
        loras = LoraRepository(conn, models_root=resolved.comfy_models_root)
        # The jobs of this Mac: the rows that say what each job was. The
        # picture services read them to tell a reference card from an
        # ordinary picture.
        jobs = JobsRepository(conn, max_waiting=resolved.max_waiting_jobs)
        client = httpx.AsyncClient(
            follow_redirects=False,
            timeout=httpx.Timeout(60.0),
            trust_env=False,
        )
        # The providers that are described by data are read and checked
        # before any connector is built: a definition that is not exactly
        # right is never built out of.
        shipped, custom = load_definitions(resolved.data_root)
        # Injected connectors are test/application-owned and need no provider
        # key. In particular, do not touch the operator's real keychain while
        # constructing an isolated app with fakes.
        secrets = (
            await definition_secrets(shipped + custom)
            if connectors is None
            else {}
        )
        built = (
            list(connectors)
            if connectors is not None
            else build_connectors(
                resolved,
                client,
                preferences_provider=lambda: preferences_api.read_preferences(conn),
                lora_lookup=loras.get,
                definitions=shipped + custom,
                custom_ids=frozenset(item.id for item in custom),
                secrets=secrets,
                edition=app.state.edition,
            )
        )
        if app.state.edition is not None and connectors is not None:
            # The connectors that were handed in are filtered the same way
            # as the ones this product builds: a service the edition does
            # not have is not here at all.
            built = [
                connector
                for connector in built
                if app.state.edition.allows_service(connector.spec.id)
            ]
        # Which model files the picture service holds is asked for once at
        # the start, so that the first screen already knows what may be
        # drawn. A remote service may be slow: the answer is bounded and
        # kept, so that the screens do not wait for it again.
        for connector in built:
            refresh = getattr(connector, "refresh_snapshot", None)
            if not callable(refresh):
                refresh = getattr(connector, "refresh_installed", None)
            if not callable(refresh):
                continue
            try:
                await refresh()
            except Exception as exc:  # noqa: BLE001 - a model check is not a reason to stop
                LOGGER.warning(
                    "the model files could not be read: %s", sanitize_exception(exc)
                )
        registry = ConnectorRegistry(
            built,
            settings=resolved,
            preferences_provider=lambda: preferences_api.read_preferences(conn),
            definitions=shipped + custom,
            edition=app.state.edition,
        )
        # The local picture service already knows how to make one bounded
        # health check. Publish that result before the first bootstrap so
        # Settings and Create agree when ComfyUI is not answering.
        for connector in built:
            probe = getattr(connector, "probe", None)
            if not callable(probe):
                continue
            try:
                outcome = await probe()
                if isinstance(outcome, ConnectorSpec):
                    registry.replace_spec(outcome.id, outcome)
            except Exception as exc:  # noqa: BLE001 - a failed probe is a state, not a crash
                LOGGER.warning(
                    "the picture service could not be checked: %s",
                    sanitize_exception(exc),
                )
        artifacts = ArtifactsRepository(conn, artifacts_root=resolved.artifacts_root)
        assets = AssetsRepository(conn, assets_root=resolved.assets_root, artifacts=artifacts)
        videos = ReferenceVideosRepository(conn, videos_root=resolved.videos_root)
        presets = PresetsRepository(conn)
        recipes = RecipesRepository(conn)
        _seed_examples_once(resolved, presets)
        _seed_card_pose_examples_once(resolved, presets)
        _seed_old_studio_examples_once(resolved, presets)
        _seed_shorts_prompts_once(resolved, presets)
        _seed_starter_recipes_once(resolved, recipes, registry)
        should_seed_pose_sheets = (
            connectors is None if seed_pose_sheets is None else seed_pose_sheets
        )
        if should_seed_pose_sheets:
            _seed_pose_sheets_once(resolved, assets)
        provider_requests = ProviderRequestsRepository(conn)
        cost_ledger = CostLedgerRepository(conn)
        # The pictures that stand for the things the operator keeps: the
        # saved prompts, the poses in words and the expressions.
        cover_kinds = build_kinds(
            presets=presets,
            conn=conn,
            preferences=lambda: preferences_api.read_preferences(conn),
        )
        runner = JobRunner(
            settings=resolved,
            registry=registry,
            jobs=jobs,
            artifacts=artifacts,
            assets=assets,
            loras=loras,
            presets=presets,
            cover_stores={kind: spec.store for kind, spec in cover_kinds.items()},
            preferences_provider=lambda: preferences_api.read_preferences(conn),
            videos=videos,
            provider_requests=provider_requests,
            cost_ledger=cost_ledger,
        )
        recipe_driver = RecipeDriver(
            app=app,
            recipes=recipes,
            jobs=jobs,
            assets=assets,
            runner=runner,
        )
        # The pictures that stand for the saved prompts, and the sweep
        # that makes them.
        covers = CoverRunner(
            registry=registry,
            jobs=jobs,
            artifacts=artifacts,
            presets=presets,
            runner=runner,
            runs=CoverRunsRepository(conn),
            kinds=cover_kinds,
        )
        app.state.settings = resolved
        app.state.db = conn
        app.state.client = client
        app.state.registry = registry
        #: The providers of this Mac, as they were read at the start.
        #: No key is in them and none may be put in them.
        app.state.provider_definitions = shipped + custom
        app.state.jobs = jobs
        app.state.artifacts = artifacts
        app.state.assets = assets
        app.state.videos = videos
        app.state.loras = loras
        app.state.presets = presets
        app.state.recipes = recipes
        app.state.provider_requests = provider_requests
        app.state.cost_ledger = cost_ledger
        app.state.runner = runner
        app.state.recipe_driver = recipe_driver
        app.state.covers = covers
        try:
            await runner.start()
            await recipe_driver.reconcile()
            # The cards that were running when the product stopped are
            # found again, so that a card is never laid out twice.
            from studio_mac import cards as cards_module
            from studio_mac import pose_cards as pose_cards_module

            await cards_module.engine_for(app).restore()
            # The cuts of a card into poses come back too: the panels
            # that are done stay done.
            await pose_cards_module.engine_for(app).restore()
            # The sweep of the prompt pictures comes back only when it
            # was running when the Mac stopped.
            await covers.restore()
            recheck = asyncio.create_task(recheck_down_services(registry, built))
            yield
        finally:
            recheck.cancel()
            await covers.shutdown()
            await recipe_driver.shutdown()
            await runner.stop()
            await client.aclose()
            conn.close()

    app = FastAPI(title="Studio Mac", version=__version__, lifespan=lifespan)
    app.include_router(bootstrap_api.router)
    app.include_router(jobs_api.router)
    from studio_mac.api import media as media_api

    app.include_router(media_api.router)
    app.include_router(import_thumbs_api.router)
    app.include_router(videos_api.router)
    app.include_router(assets_api.router)
    app.include_router(libraries_api.router)
    app.include_router(loras_api.router)
    app.include_router(pose_maker_api.router)
    app.include_router(pose_cards_api.router)
    app.include_router(comfy_outputs_api.router)
    app.include_router(presets_api.router)
    app.include_router(recipes_api.router)
    app.include_router(covers_api.router)
    app.include_router(tools_api.router)
    app.include_router(cards_api.router)
    app.include_router(estimates_api.router)
    app.include_router(preferences_api.router)
    app.include_router(spend_api.router)
    app.include_router(service_keys_api.router)
    app.include_router(providers_api.router)
    app.include_router(settings_api.router)
    app.include_router(prompts_api.router)
    app.include_router(advisor_api.router)
    app.include_router(agent_api.router)
    app.include_router(guide_api.router)
    app.include_router(about_api.router)
    app.include_router(title_card_api.router)
    _add_exception_handlers(app)
    _add_static(app)
    _add_settings_guard(app)
    return app


def _add_settings_guard(app: FastAPI) -> None:
    """The guard on the routes that change this Mac.

    A change must come from the page this Mac served: the custom header,
    the same origin, and the same fetch site. The settings themselves are
    never kept in a cache.
    """

    @app.middleware("http")
    async def settings_guard(request: Request, call_next):
        refusal = security_api.guard(request)
        if refusal is not None:
            return refusal
        response = await call_next(request)
        if security_api.is_settings_route(request.url.path):
            response.headers["Cache-Control"] = "no-store"
        return response


#: The application the start script serves.
app = create_app()


def _seed_examples_once(settings, presets) -> None:
    """A fresh data root starts with the example prompts - once, never again.

    The marker file keeps a library the operator emptied on purpose empty.
    """

    marker = settings.data_root / "runtime" / "examples-seeded"
    if marker.exists():
        return
    from studio_mac.examples import EXAMPLE_PROMPTS

    if not presets.list():
        for example in EXAMPLE_PROMPTS:
            presets.create(name=example["name"], prompt=example["prompt"])
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("1\n", encoding="utf-8")


def _seed_card_pose_examples_once(settings, presets) -> None:
    """The prompts of the cards and the poses are seeded once, never again.

    They are seeded on their own, so that a Mac that already holds
    prompts of its own gets them as well. A prompt of the operator that
    carries the same name is left alone: the name is not taken from it.
    """

    marker = settings.data_root / "runtime" / "card-pose-prompts-seeded"
    if marker.exists():
        return
    from studio_mac.examples import CARD_POSE_EXAMPLE_PROMPTS

    taken = {str(item.name).strip().lower() for item in presets.list()}
    for example in CARD_POSE_EXAMPLE_PROMPTS:
        if str(example["name"]).strip().lower() in taken:
            continue
        presets.create(name=example["name"], prompt=example["prompt"])
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("1\n", encoding="utf-8")


def _seed_pose_sheets_once(settings, assets) -> None:
    """The pose sheets of this Mac are put in the Pose library once.

    The sheets are the guide of the card that is made in one picture: they
    are drawn by this Mac, and they never change. They are seeded on their
    own, so that a Mac that already holds poses of its own gets them as
    well. A pose of the operator that carries the same name is left alone:
    the name is not taken from it.
    """

    marker = settings.data_root / "runtime" / "pose-sheets-seeded"
    if marker.exists():
        return
    from studio_mac import pose_sheets

    for name in pose_sheets.SHEET_FILES:
        key = pose_sheets.SHEET_KEYS[name]
        if assets.find_by_legacy_import_key(key) is not None:
            continue
        try:
            assets.create_from_bytes(
                kind=AssetKind.POSE,
                display_name=name,
                content=pose_sheets.sheet_bytes(name),
                mime_type="image/png",
                legacy_import_key=key,
            )
        except StudioMacError:
            # A name that is taken is left alone: the pose of the operator
            # is never written over.
            continue
        except Exception as exc:  # noqa: BLE001 - a sheet that cannot be drawn is not a reason to stop
            LOGGER.warning(
                "the pose sheet %s could not be seeded: %s",
                name,
                sanitize_exception(exc),
            )
            continue
    if not all(
        assets.find_by_legacy_import_key(key) is not None
        for key in pose_sheets.STOCK_SHEET_KEYS
    ):
        # A sheet that is missing is tried again the next time the studio
        # starts: the marker says that the sheets are there.
        return
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("1\n", encoding="utf-8")


def _seed_old_studio_examples_once(settings, presets) -> None:
    """The starters of the old studio are seeded once, never again.

    They are seeded on their own, so that a Mac that already holds
    prompts of its own gets them as well. A prompt of the operator that
    carries the same name is left alone: the name is not taken from it.
    Every one of them carries the note that says where it came from.
    """

    marker = settings.data_root / "runtime" / "old-studio-prompts-seeded"
    from studio_mac.examples import OLD_STUDIO_NOTE, old_studio_examples, prompt_kind

    examples = old_studio_examples()
    expected = {
        str(example["name"]).strip().lower(): prompt_kind(example.get("kind"))
        for example in examples
    }
    current = presets.list()
    for item in current:
        wanted = expected.get(str(item.name).strip().lower())
        if item.note == OLD_STUDIO_NOTE and wanted is not None and item.kind != wanted:
            presets.set_kind(item.preset_id, kind=wanted)

    if marker.exists():
        return
    taken = {str(item.name).strip().lower() for item in current}
    for example in examples:
        name = str(example["name"])
        if name.strip().lower() in taken:
            continue
        try:
            presets.create(
                name=name,
                prompt=str(example["prompt"]),
                note=OLD_STUDIO_NOTE,
                kind=prompt_kind(example.get("kind")),
            )
        except StudioMacError:
            # A name that is taken is left alone: the prompt of the
            # operator is never written over.
            continue
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("1\n", encoding="utf-8")


def _seed_shorts_prompts_once(settings, presets) -> None:
    """The Shorts shelf is seeded once, never again.

    They are seeded on their own, so that a Mac that already holds
    prompts of its own gets them as well. A prompt of the operator that
    carries the same name is left alone: the name is not taken from it.
    Every one of them carries the note that says where it came from, and
    the kind that says it makes a clip.
    """

    marker = settings.data_root / "runtime" / "shorts-prompts-seeded"
    from studio_mac.examples import SHORTS_NOTE, SHORTS_PROMPTS, prompt_kind

    expected = {
        str(example["name"]).strip().lower(): prompt_kind(example.get("kind"))
        for example in SHORTS_PROMPTS
    }
    current = presets.list()
    for item in current:
        wanted = expected.get(str(item.name).strip().lower())
        if item.note == SHORTS_NOTE and wanted is not None and item.kind != wanted:
            presets.set_kind(item.preset_id, kind=wanted)

    if marker.exists():
        return
    taken = {str(item.name).strip().lower() for item in current}
    for example in SHORTS_PROMPTS:
        name = str(example["name"])
        if name.strip().lower() in taken:
            continue
        try:
            presets.create(
                name=name,
                prompt=str(example["prompt"]),
                note=SHORTS_NOTE,
                kind=prompt_kind(example.get("kind")),
            )
        except StudioMacError:
            # A name that is taken is left alone: the prompt of the
            # operator is never written over.
            continue
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("1\n", encoding="utf-8")


def _seed_starter_recipes_once(settings, recipes, registry) -> None:
    """The starter recipes are seeded once, never again.

    They are seeded on their own, so that a Mac that already holds
    recipes of its own gets them as well. A recipe of the operator that
    carries the same name is left alone: the name is not taken from it.
    The service and the engine of every card are the ones this Mac has.
    """

    marker = settings.data_root / "runtime" / "starter-recipes-seeded"
    if marker.exists():
        return
    from studio_mac import starter_recipes

    engines = starter_recipes.engines_of(registry)
    taken = {str(item.name).strip().lower() for item in recipes.list()}
    for starter in starter_recipes.STARTER_RECIPES:
        name = str(starter["name"])
        if name.strip().lower() in taken:
            continue
        try:
            payload = RecipeCreate(
                name=name,
                cards=[
                    RecipeCard.model_validate(card)
                    for card in starter_recipes.starter_cards(starter, engines)
                ],
            )
            validate_recipe(payload.cards, complete=False)
            recipes.create(
                name=payload.name,
                cards=[recipes_api._definition(card) for card in payload.cards],
            )
        except Exception as exc:  # noqa: BLE001 - one starter must not stop the others
            LOGGER.warning(
                "the starter recipe %s was not seeded: %s", name, sanitize_exception(exc)
            )
            continue
        taken.add(name.strip().lower())
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("1\n", encoding="utf-8")
