"""Which models of each service the operator has chosen, and what each one is.

The manifest of a provider is the authority. It says which models a
service has, what each of them does and what it costs. The operator may
hide some of them, and that choice is one preference:

    {"venice": ["venice_sd35", "flux_2_pro"]}

A service that is not in the mapping shows every model it has that is
shown by default. A service that is in it shows exactly what is named
there, and an empty list shows nothing at all.

The models of the Advisor and of Describe are curated in one table, and
they are chosen the same way: they belong to the cloud service that
holds the key they use.

The live list of a provider - what it has now, and what it costs now -
is not kept. It is read when the operator asks for it, and it is used to
show the price of a model next to its name. The price of a job is still
the price of the manifest: what a job costs is not changed by what the
provider says today.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from studio_mac import advisor
from studio_mac.models import (
    ServiceModelPublic,
    ServiceModelsPublic,
)
from studio_mac.providers.schema import ProviderDefinition
from studio_mac.video_costs import ticks_to_decimal

#: The words the screen shows for what a model does. The browser is told
#: the words: it holds no list of its own.
OPERATION_WORDS: dict[str, str] = {
    "t2i": "Pictures",
    "edit": "Edits",
    "video": "Video",
    "advisor": "Advisor",
    "describe": "Describe",
}

#: The operations that make a clip. They all read as one word.
VIDEO_OPERATIONS: frozenset[str] = frozenset(
    {
        "t2v",
        "i2v",
        "first_last",
        "extend",
        "restyle",
        "motion_ref",
        "refs",
        "replace",
        "audio",
        "upscale",
        "join",
        "trim",
    }
)

#: The price of a job is the price of the manifest.
PRICE_SOURCE_MANIFEST = "manifest"

#: The price of a model is the price the provider says today.
PRICE_SOURCE_LIVE = "live"


@dataclass(frozen=True, slots=True)
class ServiceModel:
    """One model of one service, as the studio knows it.

    The id the operator saves is the engine id of a manifest, or the
    curated id of a chat model. The id the provider knows the model by
    is another thing: it is what a request names.
    """

    service_id: str
    engine_id: str
    model_id: str
    label: str
    operations: tuple[str, ...]
    price_ticks: int | None
    price_display: str | None
    price_source: str
    available: bool
    set_up: bool
    selected: bool


# -- the choice of the operator ---------------------------------------------


def service_models_map(preferences: Any) -> dict[str, list[str]]:
    """The models the operator has chosen, by service.

    Nothing stored means nothing chosen: every service then shows what
    it has.
    """

    stored = getattr(preferences, "service_models", None)
    if stored is None:
        return {}
    root = getattr(stored, "root", stored)
    if not isinstance(root, Mapping):
        return {}
    found: dict[str, list[str]] = {}
    for name, ids in root.items():
        if not isinstance(ids, (list, tuple)):
            continue
        found[str(name)] = [str(item) for item in ids]
    return found


def chosen_ids(
    selection: Mapping[str, list[str]], service_id: str
) -> set[str] | None:
    """The models the operator chose for one service, or None for all.

    None means the service was never named: it shows what it has.
    """

    if service_id not in selection:
        return None
    return {str(item) for item in selection[service_id]}


def engine_ids_of(definition: ProviderDefinition) -> set[str]:
    """Every engine a manifest publishes."""

    return {
        model.engine_id
        for operation in definition.operations
        for model in operation.models
    }


def default_engine_ids(definition: ProviderDefinition) -> set[str]:
    """The engines a manifest shows when the operator chose nothing.

    A model that is not shown by default waits until it is picked.
    """

    return {
        model.engine_id
        for operation in definition.operations
        for model in operation.models
        if model.default_visible
    }


def visible_engine_ids(
    selection: Mapping[str, list[str]],
    service_id: str,
    definition: ProviderDefinition | None,
) -> set[str]:
    """The engines of one service that the operator has chosen.

    A service that was never named shows the engines that are shown by
    default. A service that was named shows exactly those that are named
    there: an engine that is not in the manifest any more is not shown,
    and an engine that is named but is not in the manifest is not there
    either.
    """

    chosen = chosen_ids(selection, service_id)
    if definition is None:
        return set()
    if chosen is None:
        return default_engine_ids(definition)
    return {engine for engine in engine_ids_of(definition) if engine in chosen}


def visible_chat_map(
    selection: Mapping[str, list[str]]
) -> dict[str, set[str]]:
    """The curated models of every Advisor provider that are shown.

    The custom service is not in it: its models are the ones the service
    itself published, and the operator hides no model of it.
    """

    return {
        provider.id: visible_chat_ids(selection, provider.id)
        for provider in advisor.PROVIDERS.values()
        if provider.models
    }


def visible_chat_ids(
    selection: Mapping[str, list[str]], provider_id: str
) -> set[str]:
    """The curated models of an Advisor provider that are still shown.

    A provider with no model left is not used at all: the operator has
    hidden every model of it.
    """

    provider = advisor.PROVIDERS.get(str(provider_id or ""))
    if provider is None:
        return set()
    curated = {model.id for model in provider.models}
    chosen = chosen_ids(selection, provider.service)
    if chosen is None:
        return curated
    return curated & chosen


# -- the catalog --------------------------------------------------------------


def _money(ticks: int | None, unit: str) -> str | None:
    """What a price is, in the words the screen shows.

    The money is never a float: it is whole ticks, and it is written as
    a text with a dollar in front of it.
    """

    if ticks is None:
        return None
    places = 4 if unit == "second" else 2
    amount = ticks_to_decimal(int(ticks), places).rstrip("0").rstrip(".")
    if not amount:
        amount = "0"
    text = "$" + amount
    if unit == "second":
        text = text + "/s"
    return text


def _manifest_price(
    operation: Any, model: Any
) -> tuple[int | None, str]:
    """The price of one job of a model, and how that price is counted."""

    cost = getattr(operation, "cost_model", None)
    if cost is None:
        return None, ""
    fixed = cost.fixed_ticks_by_model.get(model.id)
    if fixed is not None:
        return int(fixed), "job"
    rates = cost.ticks_per_second_by_model_resolution.get(model.id) or {}
    if rates:
        return min(int(value) for value in rates.values()), "second"
    return None, ""


def _kind_of(operation: str) -> str:
    """The word the screen shows for one operation."""

    if operation == "t2i":
        return OPERATION_WORDS["t2i"]
    if operation == "edit":
        return OPERATION_WORDS["edit"]
    if operation in VIDEO_OPERATIONS:
        return OPERATION_WORDS["video"]
    return operation


def _manifest_models(
    definition: ProviderDefinition, selected: set[str]
) -> list[ServiceModel]:
    """The models of one manifest, gathered under their engine."""

    found: dict[str, ServiceModel] = {}
    for operation in definition.operations:
        kind = _kind_of(operation.operation.value)
        for model in operation.models:
            ticks, unit = _manifest_price(operation, model)
            existing = found.get(model.engine_id)
            if existing is not None:
                words = existing.operations
                if kind not in words:
                    found[model.engine_id] = ServiceModel(
                        service_id=existing.service_id,
                        engine_id=existing.engine_id,
                        model_id=existing.model_id,
                        label=existing.label,
                        operations=words + (kind,),
                        price_ticks=existing.price_ticks,
                        price_display=existing.price_display,
                        price_source=existing.price_source,
                        available=existing.available,
                        set_up=existing.set_up,
                        selected=existing.selected,
                    )
                continue
            found[model.engine_id] = ServiceModel(
                service_id=definition.id,
                engine_id=model.engine_id,
                model_id=model.id,
                label=model.label or model.engine_id,
                operations=(kind,),
                price_ticks=ticks,
                price_display=_money(ticks, unit),
                price_source=PRICE_SOURCE_MANIFEST,
                available=True,
                set_up=True,
                selected=model.engine_id in selected,
            )
    return list(found.values())


def _chat_models(
    provider: advisor.Provider, selected: set[str]
) -> list[ServiceModel]:
    """The curated models of one Advisor provider."""

    found: list[ServiceModel] = []
    for model in provider.models:
        found.append(
            ServiceModel(
                service_id=provider.service,
                engine_id=model.id,
                model_id=model.id,
                label=model.label,
                operations=(OPERATION_WORDS["advisor"], OPERATION_WORDS["describe"]),
                price_ticks=None,
                price_display=None,
                price_source=PRICE_SOURCE_MANIFEST,
                available=True,
                set_up=True,
                selected=model.id in selected,
            )
        )
    return found


def catalog_for_service(
    service_id: str,
    definitions: Sequence[ProviderDefinition],
    selection: Mapping[str, list[str]],
    live: Sequence[Mapping[str, Any]] | None = None,
) -> list[ServiceModel]:
    """The models of one service, as the operator should see them.

    The live list, when there is one, says what the provider has today
    and what it costs today. A model of the live list that this studio
    does not know is shown as it is: it may not be picked, because the
    studio does not know how to make it.
    """

    definition = None
    for item in definitions:
        if item.id == service_id:
            definition = item
            break
    models: list[ServiceModel] = []
    if definition is not None:
        visible = visible_engine_ids(selection, service_id, definition)
        models = _manifest_models(definition, visible)
    for provider in advisor.PROVIDERS.values():
        if provider.service != service_id:
            continue
        visible = visible_chat_ids(selection, provider.id)
        models.extend(_chat_models(provider, visible))
    return _with_live(service_id, models, live)


def _with_live(
    service_id: str,
    models: list[ServiceModel],
    live: Sequence[Mapping[str, Any]] | None,
) -> list[ServiceModel]:
    """The live list laid over the models of the studio.

    The price of the provider wins for the showing: the operator wants
    to know what a model costs today. The price of a job is not touched
    by it.
    """

    if not live:
        return models
    found: list[ServiceModel] = []
    known: set[str] = set()
    for model in models:
        known.add(model.model_id)
        found.append(model)
    for item in live:
        model_id = str(item.get("id") or "")
        if not model_id or model_id in known:
            continue
        known.add(model_id)
        ticks = item.get("price_ticks")
        ticks = int(ticks) if isinstance(ticks, int) else None
        found.append(
            ServiceModel(
                service_id=service_id,
                engine_id=model_id,
                model_id=model_id,
                label=str(item.get("label") or model_id),
                operations=(),
                price_ticks=ticks,
                price_display=_money(ticks, "job"),
                price_source=PRICE_SOURCE_LIVE,
                available=bool(item.get("available", True)),
                set_up=False,
                selected=False,
            )
        )
    return _with_live_prices(found, live)


def _with_live_prices(
    models: list[ServiceModel], live: Sequence[Mapping[str, Any]]
) -> list[ServiceModel]:
    """The price of today laid over the models of the studio."""

    prices: dict[str, Mapping[str, Any]] = {}
    for item in live:
        model_id = str(item.get("id") or "")
        if model_id:
            prices[model_id] = item
    if not prices:
        return models
    found: list[ServiceModel] = []
    for model in models:
        item = prices.get(model.model_id)
        if item is None:
            found.append(model)
            continue
        ticks = item.get("price_ticks")
        ticks = int(ticks) if isinstance(ticks, int) else None
        found.append(
            ServiceModel(
                service_id=model.service_id,
                engine_id=model.engine_id,
                model_id=model.model_id,
                label=model.label,
                operations=model.operations,
                price_ticks=ticks if ticks is not None else model.price_ticks,
                price_display=(
                    _money(ticks, "job")
                    if ticks is not None
                    else model.price_display
                ),
                price_source=(
                    PRICE_SOURCE_LIVE if ticks is not None else model.price_source
                ),
                available=bool(item.get("available", model.available)),
                set_up=model.set_up,
                selected=model.selected,
            )
        )
    return found


def service_ids(definitions: Sequence[ProviderDefinition]) -> list[str]:
    """The services that have models to choose from."""

    found: list[str] = []
    for definition in definitions:
        if definition.id not in found:
            found.append(definition.id)
    for provider in advisor.PROVIDERS.values():
        if provider.service and provider.service not in found:
            found.append(provider.service)
    return found


def catalog(
    service_id: str,
    definitions: Sequence[ProviderDefinition],
    selection: Mapping[str, list[str]],
    live: Sequence[Mapping[str, Any]] | None = None,
) -> ServiceModelsPublic:
    """The models of one service, as the screen shows them."""

    models = catalog_for_service(service_id, definitions, selection, live)
    return ServiceModelsPublic(
        service_id=service_id,
        models=[public_model(model) for model in models],
        can_refresh=can_refresh(service_id, definitions),
        checked=bool(live),
    )


def can_refresh(
    service_id: str, definitions: Sequence[ProviderDefinition]
) -> bool:
    """Whether the live list of a service may be asked for."""

    for definition in definitions:
        if definition.id == service_id:
            return bool(definition.model_catalogs)
    return False


def public_model(model: ServiceModel) -> ServiceModelPublic:
    """One model of one service, as the browser reads it."""

    return ServiceModelPublic(
        service_id=model.service_id,
        engine_id=model.engine_id,
        model_id=model.model_id,
        label=model.label,
        operations=list(model.operations),
        price_ticks=model.price_ticks,
        price_display=model.price_display,
        price_source=model.price_source,
        available=model.available,
        set_up=model.set_up,
        selected=model.selected,
    )


def catalogs(
    definitions: Sequence[ProviderDefinition],
    selection: Mapping[str, list[str]],
    live: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
) -> list[ServiceModelsPublic]:
    """The models of every service that has some."""

    found: list[ServiceModelsPublic] = []
    for service_id in service_ids(definitions):
        models = catalog_for_service(
            service_id,
            definitions,
            selection,
            (live or {}).get(service_id),
        )
        if not models:
            continue
        found.append(
            ServiceModelsPublic(
                service_id=service_id,
                models=[public_model(model) for model in models],
                can_refresh=can_refresh(service_id, definitions),
                checked=bool(live and live.get(service_id)),
            )
        )
    return found


# -- what may be saved --------------------------------------------------------


def known_service_ids(definitions: Sequence[ProviderDefinition]) -> set[str]:
    """The services that may be named in the choice of the operator."""

    return set(service_ids(definitions))


def known_model_ids(
    service_id: str, definitions: Sequence[ProviderDefinition]
) -> set[str]:
    """The models that may be named in the choice of the operator."""

    found: set[str] = set()
    for definition in definitions:
        if definition.id == service_id:
            found |= engine_ids_of(definition)
    for provider in advisor.PROVIDERS.values():
        if provider.service == service_id:
            found |= {model.id for model in provider.models}
    return found
