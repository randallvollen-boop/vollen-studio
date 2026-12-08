"""The settings of this Mac: what it holds, what it may do, and how it is set up.

* GET  /api/settings                — everything the screen shows.
* PATCH /api/settings/runtime       — the runtime env file.
* POST /api/settings/comfy/test     — try one picture service address.
* POST /api/settings/restart        — start this Mac again with the new file.
* GET  /api/settings/logs           — the error log.
* GET  /api/settings/logs/download  — the error log, sanitized.
* POST /api/settings/logs/clear     — empty the error log.
* POST /api/settings/refusal-log/open — open the refusal log, for the
  operator alone. The answer says whether it was opened; the path of the
  file and the words inside it are never returned.

Most of the changes are restart-applied: the settings, the connectors, the
registry and the keys are built together, so a change of the runtime file is
only taken into use when this Mac starts again. Two of them are not: the
switch of a service and the hosts of the importer are taken in at once, so
they need no restart.
"""

from __future__ import annotations

from urllib.parse import urlsplit

import asyncio
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import Response

from studio_mac import __version__, keys
from studio_mac import host
from studio_mac import consoles
from studio_mac import editions
from studio_mac import key_services
from studio_mac import provider_models
from studio_mac import refusal_log
from studio_mac.api.preferences import read_preferences
from studio_mac.config import (
    EDITABLE_SERVICE_FIELDS,
    EDITABLE_SERVICE_FIELDS_BY_SERVICE,
    RUNTIME_FIELD_BY_NAME,
    RUNTIME_FIELDS_BY_SERVICE,
    Settings,
    atomic_write,
    parse_env_file,
    read_runtime_values,
    render_env_file,
    runtime_defaults,
    runtime_env_path,
    validate_comfy_url,
    validate_env_value,
)
from studio_mac.errors import StudioMacError
from studio_mac.families import comfy_folder
from studio_mac.families import families as model_families
from studio_mac.logging_setup import clear_log, get_logger, log_metadata, read_log
from studio_mac.machine_advice import (
    FULL,
    MEDIUM,
    SMALL,
    advice_of,
    detect_machine,
    family_sizes,
    size_label,
    size_room_gb,
    summary_line,
)
from studio_mac.models import (
    AboutPublic,
    ComfyPublic,
    ComfyTestRequest,
    ComfyTestResponse,
    ConnectorKind,
    ConnectorState,
    FamilyMachinePublic,
    FamilyPublic,
    FamilyTierPublic,
    LogsClearResponse,
    LogPublic,
    MachinePublic,
    ModelStatusPublic,
    PrivacyClass,
    PublicCounts,
    RuntimeLimitsPublic,
    RuntimePublic,
    RuntimeResponse,
    ServiceRuntimePublic,
    RuntimeUpdate,
    RestartResponse,
    ServiceFieldPublic,
    ServiceKeyPublic,
    ServiceModelsPublic,
    ServicePublic,
    SettingsResponse,
    StoragePublic,
    TierFilePublic,
)
from studio_mac.video_costs import ticks_to_decimal
from studio_mac.pose_maker import public_settings as pose_maker_settings
from studio_mac.registry import COMFY_CONNECTOR_ID

LOGGER = get_logger("studio_mac.api.settings")

router = APIRouter()

#: The folder that holds the scripts of this checkout.
PROJECT_DIR = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = PROJECT_DIR / "scripts"

#: The script that stops this Mac and starts it again.
RESTART_SCRIPT = SCRIPTS_DIR / "restart_studio_mac.sh"

#: The script that stops this computer and starts it again, on Windows.
RESTART_SCRIPT_WINDOWS = SCRIPTS_DIR / "restart_vollen_studio.ps1"

#: The job states that mean this Mac is busy.
BUSY_STATES = ("queued", "submitted", "running", "fetching")

#: What each kind of service does with the words and the pictures.
PRIVACY_LABELS = {
    "local_only": "Stays on this Mac",
    "private_network": "Your ComfyUI",
    "tailnet": "Goes to your tailnet",
    "offbox_media": "Pictures leave this Mac",
    "offbox_description": "Words leave this Mac",
}

#: The runtime field of the hosts the importer may fetch from.
IMPORT_HOSTS_FIELD = "STUDIO_MAC_IMPORT_ALLOW_HOSTS"


def privacy_labels() -> dict[str, str]:
    """The privacy of each kind of service, in the words of this machine."""

    machine = host.device_phrase()
    return {
        key: value.replace("this Mac", machine)
        for key, value in PRIVACY_LABELS.items()
    }


def _allowed_services(app) -> frozenset[str] | None:
    """The services this Mac has, when it has an edition.

    None means there is no edition: every service is allowed, and
    nothing is filtered.
    """

    return editions.allowed_services(getattr(app.state, "edition", None))


def _service_allowed(allowed: frozenset[str] | None, service_id: str) -> bool:
    """Whether a service may be published on this Mac."""

    if allowed is None:
        return True
    return str(service_id or "") in allowed


def restart_script() -> Path:
    """The script that stops this machine and starts it again."""

    return RESTART_SCRIPT_WINDOWS if host.is_windows() else RESTART_SCRIPT


def _restart_command(script: Path) -> list[str]:
    """The command that runs the restart script of this machine."""

    if host.is_windows():
        return [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
        ]
    return ["/bin/bash", str(script)]


def _restart_flags() -> dict:
    """The flags that keep the restart script out of this process."""

    if host.is_windows():
        flags = getattr(subprocess, "DETACHED_PROCESS", 0)
        flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        return {"creationflags": flags}
    return {"start_new_session": True}


# --------------------------------------------------------------------------
# the running configuration
# --------------------------------------------------------------------------


def running_values(settings: Settings) -> dict[str, str]:
    """The runtime values this process was started with."""

    values = runtime_defaults()
    values["STUDIO_MAC_COMFY_ENABLED"] = "1" if settings.comfy_enabled else "0"
    values["STUDIO_MAC_COMFY_URL"] = settings.comfy_base_url
    values["STUDIO_MAC_COMFY_AUTH_HEADER"] = settings.comfy_auth_header
    values["STUDIO_MAC_COMFY_OUTPUT_ROOT"] = str(settings.comfy_output_root)
    values["STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT"] = str(
        settings.comfy_owned_output_root
    )
    values["STUDIO_MAC_COMFY_MODELS_ROOT"] = str(settings.comfy_models_root)
    values["STUDIO_MAC_MINIMAX_DESCRIBE_ENABLED"] = (
        "1" if settings.minimax_describe_enabled else "0"
    )
    values["STUDIO_MAC_MINIMAX_DESCRIBE_URL"] = settings.minimax_describe_url
    values["STUDIO_MAC_MINIMAX_DESCRIBE_MODEL"] = settings.minimax_describe_model
    values["STUDIO_MAC_MINIMAX_DESCRIBE_TIMEOUT_S"] = str(
        int(settings.minimax_describe_timeout_s)
    )
    values["STUDIO_MAC_MINIMAX_IMAGE_ENABLED"] = (
        "1" if settings.minimax_image_enabled else "0"
    )
    values["STUDIO_MAC_MINIMAX_IMAGE_URL"] = settings.minimax_image_url
    values["STUDIO_MAC_MINIMAX_IMAGE_MODEL"] = settings.minimax_image_model
    values["STUDIO_MAC_MINIMAX_IMAGE_TIMEOUT_S"] = str(
        int(settings.minimax_image_timeout_s)
    )
    values["STUDIO_MAC_GEMINI_IMAGE_ENABLED"] = (
        "1" if settings.gemini_image_enabled else "0"
    )
    values["STUDIO_MAC_GEMINI_IMAGE_URL"] = settings.gemini_image_url
    values["STUDIO_MAC_GEMINI_IMAGE_MODEL"] = settings.gemini_image_model
    values["STUDIO_MAC_GEMINI_IMAGE_TIMEOUT_S"] = str(
        int(settings.gemini_image_timeout_s)
    )
    values["STUDIO_MAC_META_MUSE_ENABLED"] = "1" if settings.meta_muse_enabled else "0"
    values["STUDIO_MAC_META_MUSE_URL"] = settings.meta_muse_url
    values["STUDIO_MAC_META_MUSE_MODEL"] = settings.meta_muse_model
    values["STUDIO_MAC_META_MUSE_TIMEOUT_S"] = str(int(settings.meta_muse_timeout_s))
    values["STUDIO_MAC_SEEDANCE_ENABLED"] = "1" if settings.seedance_enabled else "0"
    values["STUDIO_MAC_SEEDANCE_URL"] = settings.seedance_url
    values["STUDIO_MAC_SEEDANCE_MODEL"] = settings.seedance_model
    values["STUDIO_MAC_SEEDANCE_TIMEOUT_S"] = str(int(settings.seedance_timeout_s))
    values["STUDIO_MAC_XAI_GROK_ENABLED"] = "1" if settings.xai_grok_enabled else "0"
    values["STUDIO_MAC_XAI_GROK_URL"] = settings.xai_grok_url
    values["STUDIO_MAC_XAI_GROK_MODEL"] = settings.xai_grok_model
    values["STUDIO_MAC_XAI_GROK_TIMEOUT_S"] = str(int(settings.xai_grok_timeout_s))
    values["STUDIO_MAC_VENICE_ENABLED"] = "1" if settings.venice_enabled else "0"
    values["STUDIO_MAC_OPENAI_ENABLED"] = "1" if settings.openai_enabled else "0"
    values["STUDIO_MAC_DISK_FLOOR_GB"] = str(
        settings.render_min_free_bytes // (1024 * 1024 * 1024)
    )
    values["STUDIO_MAC_QUEUE_LIMIT"] = str(settings.max_waiting_jobs)
    values["STUDIO_MAC_IMPORT_ALLOW_HOSTS"] = settings.import_allow_hosts
    return values


def live_runtime_fields(app) -> frozenset[str]:
    """The runtime fields this Mac takes in while it runs.

    A switch of a service is given to the connector at once, so a service
    the operator turned on is in use without a restart. The hosts of the
    importer are read when a page is fetched, so they too are in use at
    once.

    The ComfyUI is not among them: it is built with this Mac, and it is
    built again at the next start. A service this Mac never built is not
    among them either: it cannot be built while this Mac runs.
    """

    registry = getattr(app.state, "registry", None)
    names = {IMPORT_HOSTS_FIELD}
    for service_id, fields in RUNTIME_FIELDS_BY_SERVICE.items():
        enabled = fields.get("enabled")
        if enabled is None:
            continue
        if service_id == COMFY_CONNECTOR_ID:
            continue
        connector = registry.connector(service_id) if registry is not None and registry.has(service_id) else None
        if not callable(getattr(connector, "use_enabled", None)):
            continue
        names.add(enabled.name)
    return frozenset(names)


def restart_required(
    settings: Settings, values: dict[str, str], live: frozenset[str]
) -> bool:
    """Whether this Mac must start again before the file is in use.

    A field that this Mac took in while it runs counts as running: the
    file and the running Mac agree about it, and no restart is needed.
    """

    running = running_values(settings)
    return (
        {name: value for name, value in running.items() if name not in live}
        != {name: value for name, value in values.items() if name not in live}
    )


def _comfy_privacy(settings: Settings, spec) -> str:
    """The privacy of the picture service, in the words of the screen.

    A ComfyUI on this Mac keeps everything here. A ComfyUI on the
    operator's own network is named, and the pictures stay in the house:
    no question is asked for every picture. A ComfyUI somewhere in the
    world needs the consent that every off-box service needs.
    """

    if not settings.comfy_is_remote:
        return host.device_phrase(capital=True)
    if spec.privacy_class is PrivacyClass.OFFBOX_MEDIA:
        return privacy_labels()["offbox_media"]
    return settings.comfy_label


def _services(
    settings: Settings, values: dict[str, str], app, month_key: str | None
) -> list[ServicePublic]:
    """One card per service: what it is, and what may be changed.

    Two kinds of service are published. A service with a connector is a
    service the studio may send work to. A service that carries a key
    only is published too, and it says so: the studio keeps the key and
    waits, and the screen puts it away with the services that are rarely
    wanted.

    An edition says which services this Mac has: the cards of the
    others are not published at all.
    """

    statuses = keys.read_statuses(settings.data_root)
    labels = privacy_labels()
    allowed = _allowed_services(app)
    found: list[ServicePublic] = []
    for spec in app.state.registry.public_specs():
        if not _service_allowed(allowed, spec.id):
            continue
        runtime_fields = RUNTIME_FIELDS_BY_SERVICE.get(spec.id, {})
        editable_names = EDITABLE_SERVICE_FIELDS_BY_SERVICE.get(spec.id, ())
        fields: list[ServiceFieldPublic] = []
        for name in EDITABLE_SERVICE_FIELDS:
            env_field = runtime_fields.get(name)
            if env_field is None:
                continue
            raw = values.get(env_field.name, "")
            if name == "enabled":
                shown: str | bool | float | None = raw == "1"
            elif name == "timeout_s":
                shown = float(raw) if raw else None
            else:
                shown = raw or None
            fields.append(
                ServiceFieldPublic(
                    name=name, editable=name in editable_names, value=shown
                )
            )
        if spec.id in statuses:
            present = bool(statuses[spec.id].get("present"))
            saved_at = statuses[spec.id].get("saved_at")
        else:
            present = bool(spec.key_present)
            saved_at = None
        enabled_field = runtime_fields.get("enabled")
        enabled = spec.enabled
        if enabled_field is not None:
            enabled = values.get(enabled_field.name, "0") == "1"
        privacy = labels.get(spec.privacy_class.value, host.device_phrase(capital=True))
        if spec.id == COMFY_CONNECTOR_ID:
            privacy = _comfy_privacy(settings, spec)
        month_spend = _month_spend(app, spec.id, month_key)
        found.append(
            ServicePublic(
                id=spec.id,
                label=spec.label,
                console_url=consoles.console_of(spec.id),
                key_url=consoles.key_page_of(spec.id),
                kind=spec.kind,
                privacy=privacy,
                cost=spec.cost_hint,
                latency=spec.latency_hint,
                state=spec.health,
                health_reason=spec.health_reason,
                enabled=enabled,
                needs_key=spec.id in keys.KEY_SERVICE_IDS,
                key=ServiceKeyPublic(present=present, saved_at=saved_at),
                fields=fields,
                month_spend_ticks=month_spend,
                month_spend_display=(
                    ticks_to_decimal(month_spend)
                    if month_spend is not None
                    else None
                ),
                key_only=False,
                working=spec.health != ConnectorState.NOT_SET_UP,
            )
        )
    found.extend(_key_only_services(statuses, allowed))
    return found


def _key_only_services(
    statuses: dict[str, dict[str, Any]], allowed: frozenset[str] | None
) -> list[ServicePublic]:
    """The services that carry a key and have no connector of their own.

    They are published with the same shape as the other services, so that
    the screen may show them the same way: they are services that have
    a key, and nothing else. The studio says plainly that it cannot
    send work to them yet.

    An edition says which services this Mac has: the ones it does not
    have are not published.
    """

    found: list[ServicePublic] = []
    for service in key_services.KEY_SERVICES:
        if not _service_allowed(allowed, service.id):
            continue
        status = statuses.get(service.id, {})
        found.append(
            ServicePublic(
                id=service.id,
                label=service.label,
                console_url=consoles.console_of(service.id),
                key_url=consoles.key_page_of(service.id),
                kind=ConnectorKind.API,
                privacy="Nothing is sent to this service yet.",
                state=ConnectorState.NOT_SET_UP,
                enabled=False,
                needs_key=True,
                key=ServiceKeyPublic(
                    # A key saved before Settings knew this service is
                    # still a key: the start script put it in the
                    # environment.
                    present=bool(status.get("present"))
                    or bool(os.environ.get(service.account)),
                    saved_at=status.get("saved_at"),
                ),
                fields=[],
                key_only=True,
                working=False,
            )
        )
    return found


def _month_key(preferences) -> str | None:
    """The current month in the operator's saved timezone."""

    try:
        zone = ZoneInfo(preferences.spend.operator_timezone)
        return datetime.now(timezone.utc).astimezone(zone).strftime("%Y-%m")
    except Exception:  # noqa: BLE001 - the settings must render without it
        LOGGER.warning("the operator timezone could not be read")
        return None


def _month_spend(app, connector_id: str, month_key: str | None) -> int | None:
    """What this service has cost this month, in ticks.

    None when it has cost nothing: a service that never spent anything
    says nothing about money.
    """

    if month_key is None:
        return None
    try:
        spent = app.state.cost_ledger.spend_since(
            provider=connector_id, month_key=month_key
        )
    except Exception:  # noqa: BLE001 - the settings must render without it
        LOGGER.warning("the spend of %s could not be read", connector_id)
        return None
    return spent if spent > 0 else None


def _saved_runtime_value(settings: Settings, name: str) -> str | None:
    """The address the runtime file carries, when it carries one.

    The file is the truth for the next start of this Mac. When it says
    nothing about the address, the one this Mac runs with is shown.
    """

    path = runtime_env_path(settings.data_root)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    found = parse_env_file(text).get(name)
    return found or None


def _comfy_public(settings: Settings, app) -> ComfyPublic:
    """The picture service: where it is, and whether it carries a token.

    The token itself is never here: only whether one is saved.
    """

    statuses = keys.read_statuses(settings.data_root)
    status = statuses.get(COMFY_CONNECTOR_ID, {})
    present = bool(status.get("present")) or settings.comfy_auth_token is not None
    return ComfyPublic(
        url=_saved_runtime_value(settings, "STUDIO_MAC_COMFY_URL") or settings.comfy_base_url,
        host=settings.comfy_host,
        mode=settings.comfy_mode,
        label=settings.comfy_label,
        is_remote=settings.comfy_is_remote,
        token_present=present,
        allow_public=settings.comfy_allow_public,
    )


def _runtime_public(
    settings: Settings,
    values: dict[str, str],
    path: Path,
    allowed: frozenset[str] | None = None,
    live: frozenset[str] = frozenset(),
) -> RuntimePublic:
    """The runtime configuration, as the file holds it.

    An edition says which services this Mac has: the rows of the others
    are not published.
    """

    services: list[ServiceRuntimePublic] = []
    for service_id in sorted(RUNTIME_FIELDS_BY_SERVICE):
        if not _service_allowed(allowed, service_id):
            continue
        fields = RUNTIME_FIELDS_BY_SERVICE[service_id]
        enabled = False
        if "enabled" in fields:
            enabled = values.get(fields["enabled"].name, "0") == "1"
        url = values.get(fields["url"].name) or None if "url" in fields else None
        model = values.get(fields["model"].name) or None if "model" in fields else None
        label = values.get(fields["label"].name) or None if "label" in fields else None
        timeout: float | None = None
        if "timeout_s" in fields:
            raw = values.get(fields["timeout_s"].name)
            timeout = float(raw) if raw else None
        services.append(
            ServiceRuntimePublic(
                id=service_id,
                enabled=enabled,
                url=url,
                label=label,
                model=model,
                timeout_s=timeout,
            )
        )
    hosts = [
        name.strip()
        for name in values.get("STUDIO_MAC_IMPORT_ALLOW_HOSTS", "").split(",")
        if name.strip()
    ]
    return RuntimePublic(
        env_path=str(path),
        services=services,
        limits=RuntimeLimitsPublic(
            disk_floor_bytes=int(values.get("STUDIO_MAC_DISK_FLOOR_GB", "8"))
            * 1024
            * 1024
            * 1024,
            queue_limit=int(values.get("STUDIO_MAC_QUEUE_LIMIT", "12")),
        ),
        comfy_output_root=values.get("STUDIO_MAC_COMFY_OUTPUT_ROOT", ""),
        comfy_owned_output_root=values.get("STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT", ""),
        comfy_models_root=values.get("STUDIO_MAC_COMFY_MODELS_ROOT", ""),
        import_allow_hosts=hosts,
        restart_required=restart_required(settings, values, live),
    )


def _storage(settings: Settings, counts: PublicCounts) -> StoragePublic:
    """How much room this Mac has, and where it keeps its work."""

    used = free = total = 0
    try:
        usage = shutil.disk_usage(settings.data_root)
        used = int(usage.used)
        free = int(usage.free)
        total = int(usage.total)
    except OSError:
        pass
    return StoragePublic(
        data_path=str(settings.data_root),
        used_bytes=used,
        free_bytes=free,
        total_bytes=total,
        render_reserve_bytes=settings.render_min_free_bytes,
        counts=counts,
    )


def _logs(settings: Settings) -> LogPublic:
    """The error log of this Mac."""

    metadata = log_metadata(settings.error_log)
    return LogPublic(
        path=metadata["path"],
        size_bytes=metadata["size_bytes"],
        modified_at=metadata["modified_at"],
    )


def _about(settings: Settings) -> AboutPublic:
    """What this Mac is running."""

    return AboutPublic(
        name="Studio Mac",
        version=__version__,
        port=settings.port,
        started_at=None,
    )


def _comfy_connector(registry):
    """The picture service of this Mac, when there is one."""

    if not registry.has(COMFY_CONNECTOR_ID):
        return None
    return registry.connector(COMFY_CONNECTOR_ID)


async def _comfy_version(registry) -> str:
    """The version of the picture service, or an empty string.

    The service is asked through the connector, so that the token goes
    the way it goes everywhere else. A service that does not answer, or
    that answers without a version, reports nothing: the screen then
    says that the version is not reported.
    """

    connector = _comfy_connector(registry)
    probe = getattr(connector, "server_version", None)
    if not callable(probe):
        return ""
    try:
        answer = await probe()
    except Exception:  # noqa: BLE001 - the screen must render without it
        LOGGER.warning("the version of the picture service could not be read")
        return ""
    return str(answer or "")


async def _model_names(registry) -> dict[str, list[str] | None]:
    """The model files the picture service holds, by folder.

    A folder the service did not answer for is None: unknown, not
    empty. A picture service that is not set up holds nothing here.
    """

    connector = _comfy_connector(registry)
    probe = getattr(connector, "model_files", None)
    if not callable(probe):
        return {}
    try:
        answer = await probe()
    except Exception:  # noqa: BLE001 - the screen must render without it
        LOGGER.warning("the model files could not be read")
        return {}
    return dict(answer or {})


def _models_disk(settings: Settings) -> tuple[str, int | None]:
    """The folder that keeps the models, and the free room of its volume.

    A picture service on another machine keeps its models there: this
    Mac has no such folder, and the screen says that the files are on
    that machine.
    """

    if settings.comfy_is_remote:
        return "", None
    root = settings.comfy_models_root
    try:
        usage = shutil.disk_usage(root)
    except OSError:
        # The folder may not be there yet: the volume of the studio's
        # own folder is then the one that is measured.
        try:
            usage = shutil.disk_usage(settings.data_root)
        except OSError:
            return str(root), None
    return str(root), int(usage.free)


def _size_order(size: str) -> int:
    """How large a size is, so that the largest one wins."""

    return {SMALL: 1, MEDIUM: 2, FULL: 3}.get(size, 0)


def _family_machines(
    settings: Settings,
    memory_gb: float | None,
    names: dict[str, list[str] | None],
) -> list[FamilyMachinePublic]:
    """What every family has here, and what this machine should run.

    The sizes come from the advice of the machine and the files from
    the picture service. The two are told apart: a recommendation is
    never shown as installed, and a size that is installed is never
    called the recommended one.
    """

    wanted = family_sizes(memory_gb)
    found: list[FamilyMachinePublic] = []
    for spec in model_families(settings):
        tiers: list[FamilyTierPublic] = []
        installed = ""
        for tier in spec.tiers:
            files: list[TierFilePublic] = []
            here = 0
            for file in tier.files:
                folder = comfy_folder(file)
                held = names.get(folder)
                present = None if held is None else file.name in held
                if present is True:
                    here += 1
                files.append(
                    TierFilePublic(
                        name=file.name,
                        folder=folder,
                        present=present,
                        size_bytes=file.size_bytes,
                        sha256=file.sha256 or None,
                        source=file.source or None,
                    )
                )
            complete = bool(tier.files) and here == len(tier.files)
            tiers.append(
                FamilyTierPublic(
                    id=tier.id,
                    size=tier.size,
                    label=tier.label,
                    approx_gb=tier.approx_gb,
                    min_memory_gb=tier.min_memory_gb,
                    files=files,
                    complete=complete,
                    partial=0 < here < len(tier.files),
                )
            )
            if complete and _size_order(tier.id) > _size_order(installed):
                installed = tier.id
        installed_size = "Not known"
        for tier in tiers:
            if tier.id == installed:
                installed_size = tier.size
        recommended = wanted.get(spec.id, "")
        known = next((tier for tier in tiers if tier.id == recommended), None)
        found.append(
            FamilyMachinePublic(
                id=spec.id,
                label=spec.label,
                installed_size=installed_size,
                recommended_size=size_label(recommended) if recommended else "",
                recommended_tier_id=recommended,
                recommended_approx_gb=(
                    size_room_gb(spec.id, recommended) if recommended else 0.0
                ),
                recommended_installed=bool(known and known.complete),
                recommended_files_known=known is not None,
                tiers=tiers,
            )
        )
    return found


async def _machine(settings: Settings, registry) -> MachinePublic:
    """What this machine is, and what it may run.

    Local facts come from the cross-platform host module. When ComfyUI is
    remote, its ``system_stats`` describes the render machine instead.
    What cannot be read is left empty, and the advice then says that it
    is the safe one.
    """

    facts = await asyncio.to_thread(
        detect_machine,
        comfy_url=settings.comfy_base_url if settings.comfy_enabled else None,
        prefer_comfy=settings.comfy_is_remote,
    )
    advice = advice_of(facts.memory_gb, facts.gpu_kind, facts.vram_gb, facts.unified)
    chip = host.machine_facts().chip or ""
    disk_path, disk_free = _models_disk(settings)
    return MachinePublic(
        memory_gb=facts.memory_gb,
        gpu_kind=facts.gpu_kind,
        gpu_name=facts.gpu_name,
        vram_gb=facts.vram_gb,
        unified=facts.unified,
        source=facts.source,
        recommendation=summary_line(advice),
        family=advice.family,
        variant=advice.variant,
        max_pictures=advice.max_pictures,
        shrink_pose=advice.shrink_pose,
        notes=list(advice.notes),
        chip=chip,
        disk_free_bytes=disk_free,
        disk_path=disk_path,
        disk_is_local=not settings.comfy_is_remote,
        comfy_version=await _comfy_version(registry),
        families=_family_machines(
            settings, facts.memory_gb, await _model_names(registry)
        ),
    )


# --------------------------------------------------------------------------
# the routes
# --------------------------------------------------------------------------


def public_counts(app) -> PublicCounts:
    """How many pictures, videos, prompts and library items this Mac holds."""

    finished = app.state.jobs.completed_counts()
    assets = app.state.assets.counts()
    return PublicCounts(
        pictures=finished.get("image", 0),
        videos=finished.get("video", 0),
        presets=app.state.presets.count(),
        assets={str(kind): value for kind, value in assets.items()},
    )


async def model_status(registry, *, refresh: bool = False) -> list[ModelStatusPublic]:
    """The model files every local connector reports. A failing probe is skipped.

    The answer is kept by the connector, so that opening the screen does
    not ask a slow machine a list of questions every time. ``refresh``
    asks it again now.
    """

    found: list[ModelStatusPublic] = []
    for spec in registry.public_specs():
        if spec.id != COMFY_CONNECTOR_ID:
            continue
        probe = getattr(registry.connector(spec.id), "models_status", None)
        if probe is None:
            continue
        if refresh:
            snapshot = getattr(registry.connector(spec.id), "refresh_snapshot", None)
            if callable(snapshot):
                try:
                    await snapshot()
                except Exception:  # noqa: BLE001 - a model check is not a reason to fail
                    LOGGER.warning("the snapshot could not be read")
        try:
            for entry in await probe():
                present = entry.get("present")
                size = entry.get("size_bytes")
                found.append(
                    ModelStatusPublic(
                        name=str(entry.get("name") or ""),
                        folder=str(entry.get("folder") or ""),
                        present=present,
                        reason=None if present is not None else "Unknown",
                        family=entry.get("family"),
                        family_label=entry.get("family_label"),
                        size_bytes=int(size) if isinstance(size, int) else None,
                        source=entry.get("source") or None,
                        sha256=entry.get("sha256") or None,
                    )
                )
        except Exception:  # noqa: BLE001 - settings must render without it
            LOGGER.warning("model status probe failed for %s", spec.id)
    return found


def family_status(settings: Settings) -> list[FamilyPublic]:
    """The model families this Mac knows, and whether they are here.

    A family that is not installed is a placeholder: it has no files and
    no engine to pick, and the note says why it is not on this Mac. A
    family that is wired but whose files are missing is not a placeholder:
    the files themselves are listed under Models, with their sources.
    """

    return [
        FamilyPublic(
            id=family.id,
            label=family.label,
            installed=not family.placeholder,
            note=host.for_machine(family.note),
            max_refs=family.max_refs,
            advisor_rules_key=family.advisor_rules_key,
        )
        for family in model_families(settings)
    ]



def _origin(value: str) -> tuple[str, str, int]:
    """The scheme, host and port of an address, the port filled in."""

    parts = urlsplit(value)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return parts.scheme.lower(), (parts.hostname or "").lower(), port

@router.get("/api/settings", response_model=SettingsResponse)
async def settings(request: Request, refresh: bool = False) -> SettingsResponse:
    """Everything the settings screen shows.

    Counts, disk and the public state of every connector - and the names,
    the switches and the limits the operator may change. No key, ever.

    ``refresh`` asks the picture service again about its files and its
    nodes, instead of using the answer it kept.

    An edition says which services this Mac has. The rows of the others
    are not published, and a picture service that is not among them is
    not asked anything at all: its section is left out.
    """

    app = request.app
    settings_object: Settings = app.state.settings
    registry = app.state.registry
    counts = public_counts(app)
    path = runtime_env_path(settings_object.data_root)
    values = read_runtime_values(path)
    preferences = read_preferences(app.state.db)
    allowed = _allowed_services(app)
    comfy_here = _service_allowed(allowed, COMFY_CONNECTOR_ID)
    # The picture service of this Mac is asked about its files only when
    # it is one of the services of this Mac.
    models: list[ModelStatusPublic] = []
    if comfy_here:
        models = await model_status(registry, refresh=refresh)
    machine: MachinePublic | None = None
    if comfy_here:
        machine = await _machine(settings_object, registry)
    return SettingsResponse(
        counts=counts,
        limits=registry.limits(),
        system=registry.system(),
        connectors=registry.public_connectors(),
        models=models,
        families=family_status(settings_object),
        preferences=preferences,
        pose_maker=pose_maker_settings(registry, preferences),
        services=_services(settings_object, values, app, _month_key(preferences)),
        runtime=_runtime_public(
            settings_object, values, path, allowed, live_runtime_fields(app)
        ),
        storage=_storage(settings_object, counts),
        logs=_logs(settings_object),
        about=_about(settings_object),
        comfy=_comfy_public(settings_object, app) if comfy_here else None,
        machine=machine,
        service_models=[
            catalog
            for catalog in provider_models.catalogs(
                app.state.provider_definitions,
                provider_models.service_models_map(preferences),
            )
            if _service_allowed(allowed, catalog.service_id)
        ],
    )


@router.post(
    "/api/settings/services/{service_id}/models/refresh",
    response_model=ServiceModelsPublic,
)
async def refresh_models(service_id: str, request: Request) -> ServiceModelsPublic:
    """Ask one service what models it has now, and what they cost now.

    The answer is not kept: the list the provider sends is used to show
    the price of a model next to its name, and it is gone when the
    screen is closed. The price of a job is the price of the manifest,
    and this does not change it.
    """

    app = request.app
    registry = app.state.registry
    if not registry.has(service_id):
        raise StudioMacError(
            "invalid_request",
            f"That service is not known on {host.device_phrase()}.",
            status=404,
            field="service_id",
        )
    connector = registry.connector(service_id)
    lister = getattr(connector, "list_models", None)
    if not callable(lister):
        raise StudioMacError(
            "invalid_request",
            "That service does not publish a list of models.",
            status=422,
            field="service_id",
        )
    live = await lister()
    preferences = read_preferences(app.state.db)
    selection = provider_models.service_models_map(preferences)
    return provider_models.catalog(
        service_id, app.state.provider_definitions, selection, live
    )


@router.post("/api/settings/comfy/test", response_model=ComfyTestResponse)
async def test_comfy(payload: ComfyTestRequest, request: Request) -> ComfyTestResponse:
    """Try one picture service address and say what came back.

    The address is the one in the field, not the one this Mac runs
    with: a new address may be tried before it is saved. The token is
    the one in the keychain, and it is only used to ask the question.
    """

    app = request.app
    # Refused before any address, token or connection is used when the
    # edition leaves this ComfyUI out.
    editions.guard_service(app, COMFY_CONNECTOR_ID)
    settings_object: Settings = app.state.settings
    fallback_url = settings_object.comfy_base_url
    candidate = str(payload.url or "").strip() or fallback_url
    try:
        base = validate_comfy_url(
            candidate, allow_public=settings_object.comfy_allow_public
        )
    except StudioMacError as exc:
        return ComfyTestResponse(
            ok=False,
            code="not_allowed",
            message=exc.message,
            host=None,
        )
    header = (
        str(payload.auth_header or "").strip() or settings_object.comfy_auth_header
    )
    # The saved token goes only to the machine it was saved for.
    token = str(payload.token or "")
    if not token and fallback_url and _origin(base) == _origin(fallback_url):
        saved = settings_object.comfy_auth_token
        token = saved.get_secret_value() if saved is not None else ""
    registry = app.state.registry
    tester = None
    if registry.has(COMFY_CONNECTOR_ID):
        tester = getattr(
            registry.connector(COMFY_CONNECTOR_ID), "test_connection", None
        )
    if not callable(tester):
        return ComfyTestResponse(
            ok=False,
            code="unreachable",
            message="The picture service is not set up on this Mac.",
        )
    answer = await tester(base, auth_header=header, token=token or "")
    return ComfyTestResponse(
        ok=bool(answer.get("ok")),
        code=str(answer.get("code") or "unreachable"),
        message=str(answer.get("message") or ""),
        host=answer.get("host"),
        latency_ms=answer.get("latency_ms"),
        missing=list(answer.get("missing") or []),
    )


@router.patch("/api/settings/runtime", response_model=RuntimeResponse)
async def patch_runtime(payload: RuntimeUpdate, request: Request) -> RuntimeResponse:
    """Change the runtime env file.

    The file is the truth from the next start of this Mac on: the
    running configuration is not rebuilt in pieces.
    """

    app = request.app
    # An edition refuses the whole change, before anything is written, when
    # it names a service outside the edition (the ComfyUI block is the
    # local_comfy service).
    for service_id in payload.services:
        editions.guard_service(app, service_id)
    if payload.comfy is not None:
        editions.guard_service(app, "local_comfy")
    settings_object: Settings = app.state.settings
    path = runtime_env_path(settings_object.data_root)
    values = read_runtime_values(path)

    for service_id, change in payload.services.items():
        fields = RUNTIME_FIELDS_BY_SERVICE.get(service_id)
        if fields is None:
            raise StudioMacError(
                "invalid_request",
                f"That service is not known on {host.device_phrase()}.",
                status=400,
                field=service_id,
            )
        editable = EDITABLE_SERVICE_FIELDS_BY_SERVICE.get(service_id, ())
        for name in EDITABLE_SERVICE_FIELDS:
            wanted = getattr(change, name, None)
            if wanted is None:
                continue
            env_field = fields.get(name)
            if env_field is None:
                continue
            if name not in editable:
                raise StudioMacError(
                    "invalid_request",
                    "That setting may not be changed.",
                    status=400,
                    field=f"{service_id}.{name}",
                )
            if name == "enabled":
                values[env_field.name] = "1" if wanted else "0"
            elif name == "timeout_s":
                values[env_field.name] = validate_env_value(
                    env_field, str(int(wanted))
                )
            else:
                values[env_field.name] = validate_env_value(env_field, str(wanted))

    if payload.limits is not None:
        for name, env_name in (
            ("disk_floor_gb", "STUDIO_MAC_DISK_FLOOR_GB"),
            ("queue_limit", "STUDIO_MAC_QUEUE_LIMIT"),
        ):
            wanted = getattr(payload.limits, name, None)
            if wanted is None:
                continue
            field = RUNTIME_FIELD_BY_NAME[env_name]
            values[env_name] = validate_env_value(field, str(int(wanted)))

    if payload.comfy is not None:
        if payload.comfy.output_root is not None:
            field = RUNTIME_FIELD_BY_NAME["STUDIO_MAC_COMFY_OUTPUT_ROOT"]
            values[field.name] = validate_env_value(field, payload.comfy.output_root)
        if payload.comfy.owned_output_root is not None:
            field = RUNTIME_FIELD_BY_NAME["STUDIO_MAC_COMFY_OWNED_OUTPUT_ROOT"]
            values[field.name] = validate_env_value(
                field, payload.comfy.owned_output_root
            )
        if payload.comfy.models_root is not None:
            field = RUNTIME_FIELD_BY_NAME["STUDIO_MAC_COMFY_MODELS_ROOT"]
            values[field.name] = validate_env_value(field, payload.comfy.models_root)

    if payload.import_allow_hosts is not None:
        hosts = [host.strip() for host in payload.import_allow_hosts if host.strip()]
        values["STUDIO_MAC_IMPORT_ALLOW_HOSTS"] = ",".join(hosts)

    atomic_write(path, render_env_file(values), mode=0o600)
    live = live_runtime_fields(app)
    return RuntimeResponse(
        runtime=_runtime_public(settings_object, values, path, None, live),
        restart_required=restart_required(settings_object, values, live),
    )


@router.post("/api/settings/restart", response_model=RestartResponse, status_code=202)
async def restart(request: Request) -> RestartResponse:
    """Start this Mac again, so that the new file is in use.

    A Mac that is making a picture is never stopped: the answer says so.
    """

    app = request.app
    counts = app.state.jobs.count_by_state()
    busy = sum(int(counts.get(state, 0)) for state in BUSY_STATES)
    if busy:
        raise StudioMacError(
            "mac_busy",
            "A picture is still being made. Restart once it finishes.",
            status=409,
        )
    script = restart_script()
    if not script.is_file():
        raise StudioMacError(
            "invalid_request",
            "This checkout cannot start itself again.",
            status=409,
        )
    settings_object: Settings = app.state.settings
    # The Studio Mac switches, plus what the start script needs to find
    # the operator's home, the tools and the login keychain (which holds
    # the keys). Nothing else from this process's environment is passed on.
    allowed = {"HOME", "PATH", "USER", "LOGNAME", "TMPDIR", "LANG", "SHELL"}
    if host.is_windows():
        allowed |= {
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "PROGRAMDATA",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
        }
    environment = {
        name: value
        for name, value in os.environ.items()
        if name.startswith("STUDIO_MAC_") or name in allowed
    }
    environment.setdefault("HOME", str(Path.home()))
    if not host.is_windows():
        environment.setdefault(
            "PATH", "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        )
    environment.setdefault("STUDIO_MAC_DATA_ROOT", str(settings_object.data_root))
    environment.setdefault("STUDIO_MAC_PORT", str(settings_object.port))
    log_path = settings_object.logs_root / "restart.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(log_path, "ab")
    command = _restart_command(script)
    try:
        subprocess.Popen(
            command,
            env=environment,
            stdout=handle,
            stderr=handle,
            cwd=str(PROJECT_DIR),
            **_restart_flags(),
        )
    except OSError as exc:
        LOGGER.error("the restart helper could not be started: %s", type(exc).__name__)
        raise StudioMacError(
            "invalid_request",
            "This Mac could not start itself again.",
            status=409,
        ) from exc
    finally:
        handle.close()
    return RestartResponse(restarting=True)


@router.get("/api/settings/logs", response_model=LogPublic)
async def logs(request: Request) -> LogPublic:
    """The error log: where it is, how big it is, and when it grew."""

    return _logs(request.app.state.settings)


@router.get("/api/settings/logs/download")
async def download_logs(request: Request) -> Response:
    """The error log, as a file.

    The records were sanitized when they were written, and they are
    sanitized again on the way out.
    """

    settings_object: Settings = request.app.state.settings
    return Response(
        content=read_log(settings_object.error_log),
        media_type="text/plain",
        headers={
            "Content-Disposition": 'attachment; filename="studio-mac-errors.log"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/api/settings/logs/clear", response_model=LogsClearResponse)
async def clear_logs(request: Request) -> LogsClearResponse:
    """Empty the error log."""

    settings_object: Settings = request.app.state.settings
    try:
        size = clear_log(settings_object.error_log)
    except OSError as exc:
        raise StudioMacError(
            "invalid_request", "The log could not be cleared.", status=409
        ) from exc
    return LogsClearResponse(cleared=True, size_bytes=size)


@router.get("/api/settings/refusal-log/recent")
async def recent_refusals() -> dict:
    """The latest refusals: time, provider and code only, newest first."""

    return {"refusals": refusal_log.recent()}


@router.post("/api/settings/refusal-log/open")
async def open_refusal_log() -> dict:
    """Open the refusal log in the editor of the system.

    The answer says whether the log was opened, and nothing else. The
    path of the file and the words inside it are never in an answer: the
    log is for the operator, and the operator opens it on their own
    machine.
    """

    try:
        path = refusal_log.ensure_file()
    except OSError as exc:
        raise StudioMacError(
            "invalid_request", "The refusal log could not be opened.", status=409
        ) from exc
    command = refusal_log.opener_command(path)
    try:
        # A fixed argument list and no shell: the path is chosen by the
        # studio and never comes from the request.
        subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            **_restart_flags(),
        )
    except OSError as exc:
        raise StudioMacError(
            "invalid_request", "The refusal log could not be opened.", status=409
        ) from exc
    return {"opened": True}
