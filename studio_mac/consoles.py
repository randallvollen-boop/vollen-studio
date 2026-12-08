"""Where each cloud service keeps its own console.

The console is the provider's page for keys, usage and spend. Settings
shows a small link to it beside the service, so the operator can check
what the provider says the account has spent. A service that is not
listed here shows no link.
"""

from __future__ import annotations

#: The console of each service, by service id.
CONSOLES: dict[str, str] = {
    "xai_grok": "https://console.x.ai/",
    "openai": "https://platform.openai.com/usage",
    "venice": "https://venice.ai/settings/api",
    "meta_muse": "https://developer.meta.com/ai/",
    "gemini_image": "https://aistudio.google.com/apikey",
    "minimax_image": "https://platform.minimax.io/user-center/basic-information",
    "minimax_describe": "https://platform.minimax.io/user-center/basic-information",
    "seedance": "https://console.byteplus.com/ark",
    "civitai": "https://civitai.com/user/account",
    "openrouter": "https://openrouter.ai/settings/credits",
    "fal": "https://fal.ai/dashboard",
    "replicate": "https://replicate.com/account/billing",
    "runway": "https://dev.runwayml.com/",
    "luma": "https://lumalabs.ai/api/keys",
    "elevenlabs": "https://elevenlabs.io/app/subscription",
    "huggingface": "https://huggingface.co/settings/billing",
}


#: The provider's page where a key is made or replaced, when it is not the
#: console itself. A service that is not listed here sends the operator to
#: its console, where the keys also live.
KEY_PAGES: dict[str, str] = {
    "openai": "https://platform.openai.com/api-keys",
    "minimax_image": "https://platform.minimax.io/user-center/basic-information/interface-key",
    "minimax_describe": "https://platform.minimax.io/user-center/basic-information/interface-key",
    "openrouter": "https://openrouter.ai/settings/keys",
    "fal": "https://fal.ai/dashboard/keys",
    "replicate": "https://replicate.com/account/api-tokens",
    "elevenlabs": "https://elevenlabs.io/app/settings/api-keys",
    "huggingface": "https://huggingface.co/settings/tokens",
}


def key_page_of(service_id: str) -> str | None:
    """Where a key for a service is made: its key page, else its console."""
    return KEY_PAGES.get(service_id) or CONSOLES.get(service_id)


def console_of(service_id: str) -> str | None:
    """The console of a service, or None when it has none listed."""

    return CONSOLES.get(service_id)
