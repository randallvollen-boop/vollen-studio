"""The services that carry a key and have no connector of their own.

Some services are worth a key before the studio can send work to them.
The key lives where every other key lives - the keychain of a Mac, the
Credential Manager of a Windows computer - and it is never shown again.

A service of this list is a **placeholder**: the studio keeps the key
and waits. It never pretends that it can make a picture with it, and
the screen says so in plain words. Nothing here turns a service on, and
nothing here names a model or a price.

Two of them may be asked, with one free request, whether their key is
good: the request only says yes or no, and it costs nothing. The others
say that they cannot be checked, and no request is made at all.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class KeyService:
    """One service that carries a key and nothing else."""

    #: The name the studio knows it by.
    id: str
    #: The name the operator reads.
    label: str
    #: The keychain account (and environment name) its key lives under.
    account: str
    #: A free request that only asks whether the key is good. None when
    #: the service has no such request.
    check_url: str | None = None


#: Every service that carries a key and has no connector yet.
KEY_SERVICES: tuple[KeyService, ...] = (
    KeyService(
        id="civitai",
        label="Civitai",
        account="CIVITAI_API_TOKEN",
        check_url="https://civitai.com/api/v1/me",
    ),
    KeyService(
        id="openrouter",
        label="OpenRouter",
        account="OPENROUTER_API_KEY",
        check_url="https://openrouter.ai/api/v1/key",
    ),
    KeyService(id="fal", label="fal", account="FAL_KEY"),
    KeyService(id="replicate", label="Replicate", account="REPLICATE_API_TOKEN"),
    KeyService(id="runway", label="Runway", account="RUNWAYML_API_SECRET"),
    KeyService(id="luma", label="Luma", account="LUMA_API_KEY"),
    KeyService(id="elevenlabs", label="ElevenLabs", account="ELEVENLABS_API_KEY"),
    KeyService(id="huggingface", label="Hugging Face", account="HF_TOKEN"),
)

#: The names of the services of this list.
KEY_ONLY_SERVICE_IDS: tuple[str, ...] = tuple(service.id for service in KEY_SERVICES)

_BY_ID: dict[str, KeyService] = {service.id: service for service in KEY_SERVICES}


def service(service_id: str) -> KeyService | None:
    """The service of that name, when it is one of these."""

    return _BY_ID.get(str(service_id or ""))
