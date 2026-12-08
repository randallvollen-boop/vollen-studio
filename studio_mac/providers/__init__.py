"""Where the providers of this studio come from.

Two kinds of provider live here. A **shipped** provider is a manifest
that came with this product, under ``providers/manifests``. A **custom**
provider is one the operator wrote in Settings; it is kept in the data
root, one file per provider, and it holds no key: the key of a custom
provider lives in the keystore, under a name that is derived from the
name of the provider and that the client may not choose.

Both kinds are read the same way and are held to the same rules. A
definition that is not exactly right is refused, and the refusal happens
before any connector is built: a provider that is half understood is a
provider that may send a key somewhere it should not.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from pydantic import ValidationError

from studio_mac.config import atomic_write
from studio_mac.keystore import custom_provider_account
from studio_mac.logging_setup import get_logger
from studio_mac.providers.schema import ProviderDefinition

LOGGER = get_logger("studio_mac.providers")

#: The manifests that came with this product.
SHIPPED_MANIFEST_DIR: Path = Path(__file__).resolve().parent / "manifests"

#: The folder of the data root the custom providers are kept in.
CUSTOM_FOLDER_NAME = "providers"

#: The connectors of this studio that are not declarative. A custom
#: provider may not take the name of one of them.
BUILTIN_PROVIDER_IDS: frozenset[str] = frozenset(
    {
        "local_comfy",
        "minimax_describe",
        "minimax_image",
        "gemini_image",
        "meta_muse",
        "seedance",
        "xai_grok",
        "browser_upscale",
    }
)


class ProviderDefinitionError(Exception):
    """A provider definition may not be used.

    The message names the provider and the kind of the trouble. It never
    carries the body of a definition, a template or a value of one: the
    trouble is said to the operator, and the definition itself is not.
    """

    def __init__(self, message: str, *, provider_id: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.provider_id = provider_id


def _checked_id(provider_id: str) -> str:
    """The name of a provider, when it may be used as a file name."""

    from studio_mac.providers.schema import PROVIDER_ID

    name = str(provider_id or "").strip()
    if not PROVIDER_ID.match(name):
        raise ProviderDefinitionError(
            "that is not a provider name", provider_id=name
        )
    return name


def custom_provider_dir(data_root: Path) -> Path:
    """The folder the custom providers of this Mac are kept in."""

    return Path(data_root) / CUSTOM_FOLDER_NAME


def custom_provider_path(data_root: Path, provider_id: str) -> Path:
    """The file one custom provider is kept in."""

    name = _checked_id(provider_id)
    return custom_provider_dir(data_root) / f"{name}.json"


def definition_category(exc: ValidationError) -> str:
    """The kind of the trouble, in words that carry no value of the
    definition.

    The place of the trouble and the kind of it are said; the value that
    was refused is not, because a template may hold the words of a
    prompt.
    """

    errors = exc.errors()
    if not errors:
        return "the definition is not valid"
    first = errors[0]
    location = ".".join(str(part) for part in (first.get("loc") or ()))
    kind = str(first.get("type") or "invalid")
    if kind == "value_error":
        message = str(first.get("msg") or "")
        if message.startswith("Value error, "):
            message = message[len("Value error, ") :]
        return f"{location or 'the definition'}: {message}"
    return f"{location or 'the definition'}: {kind}"


def _read_definition(path: Path) -> ProviderDefinition:
    """One definition, read and checked."""

    name = path.name
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProviderDefinitionError(
            f"the definition {name} could not be read"
        ) from exc
    try:
        document = json.loads(text)
    except ValueError as exc:
        raise ProviderDefinitionError(
            f"the definition {name} is not JSON"
        ) from exc
    try:
        return ProviderDefinition.model_validate(document)
    except ValidationError as exc:
        provider_id = document.get("id") if isinstance(document, dict) else None
        raise ProviderDefinitionError(
            f"the definition {name} is not valid: {definition_category(exc)}",
            provider_id=str(provider_id) if isinstance(provider_id, str) else None,
        ) from exc


def load_shipped_definitions() -> tuple[ProviderDefinition, ...]:
    """The providers that came with this product."""

    directory = SHIPPED_MANIFEST_DIR
    if not directory.is_dir():
        return ()
    found: list[ProviderDefinition] = []
    for path in sorted(directory.glob("*.json")):
        if path.name.startswith("."):
            continue
        found.append(_read_definition(path))
    return tuple(found)


def load_custom_definitions(data_root: Path) -> tuple[ProviderDefinition, ...]:
    """The providers the operator wrote for this Mac."""

    directory = custom_provider_dir(data_root)
    if not directory.is_dir():
        return ()
    found: list[ProviderDefinition] = []
    for path in sorted(directory.glob("*.json")):
        if path.name.startswith("."):
            continue
        found.append(_read_definition(path))
    return tuple(found)


def validate_definitions(
    shipped: Iterable[ProviderDefinition],
    custom: Iterable[ProviderDefinition],
) -> None:
    """Whether the definitions may be used together.

    Two providers may not share a name, and a custom provider may not
    take the name of a shipped one or of one of the built-in
    connectors: a name that is taken twice would leave the registry
    with two services under one name, and the second would silently
    replace the first.
    """

    seen: set[str] = set()
    for definition in shipped:
        if definition.id in seen:
            raise ProviderDefinitionError(
                f"two providers are called {definition.id}", provider_id=definition.id
            )
        seen.add(definition.id)
    for definition in custom:
        if definition.id in seen:
            raise ProviderDefinitionError(
                f"a custom provider may not take the name {definition.id}",
                provider_id=definition.id,
            )
        if definition.id in BUILTIN_PROVIDER_IDS:
            raise ProviderDefinitionError(
                f"a custom provider may not take the name {definition.id}",
                provider_id=definition.id,
            )
        seen.add(definition.id)


def load_provider_definitions(data_root: Path) -> tuple[ProviderDefinition, ...]:
    """Every provider of this Mac, shipped and custom.

    A definition that may not be used stops the reading here: nothing
    is built out of a definition that is not exactly right.
    """

    shipped = load_shipped_definitions()
    custom = load_custom_definitions(data_root)
    validate_definitions(shipped, custom)
    return shipped + custom


def save_custom_definition(
    data_root: Path, definition: ProviderDefinition
) -> None:
    """Write one custom provider down.

    The document holds no key: the key of a custom provider lives in
    the keystore, under the name that is derived from the name of the
    provider. The file itself is written with the mode of a secret, so
    that a key is never in it and nothing else is read either.
    """

    provider_id = _checked_id(definition.id)
    account = custom_provider_account(provider_id)
    if definition.key_account != account:
        raise ProviderDefinitionError(
            f"the key account of {provider_id} must be the derived one",
            provider_id=provider_id,
        )
    path = custom_provider_path(data_root, provider_id)
    document = json.dumps(definition.to_document(), indent=2) + "\n"
    atomic_write(path, document, mode=0o600)
    LOGGER.info("custom provider saved: provider=%s", provider_id)


def delete_custom_definition(data_root: Path, provider_id: str) -> None:
    """Take one custom provider away."""

    path = custom_provider_path(data_root, provider_id)
    try:
        path.unlink()
    except FileNotFoundError:
        return
    except OSError as exc:
        raise ProviderDefinitionError(
            f"the definition of {provider_id} could not be taken away",
            provider_id=provider_id,
        ) from exc
    LOGGER.info("custom provider removed: provider=%s", provider_id)


def definition_document(definition: ProviderDefinition) -> dict[str, Any]:
    """The definition as the JSON document the browser reads."""

    return definition.to_document()
