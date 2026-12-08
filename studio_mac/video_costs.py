"""What a clip costs, and what this Mac may spend on one.

The numbers below are estimates, not a price list: the provider may change
its prices at any time, and every number this studio shows is called an
estimate for that reason. They live here, in one place, so that the screen
and the guard never disagree about the same clip.

The money is counted in TICKS: ten thousand million of them make a dollar.
A tick is a whole number, and the money of this product is never a float:
the estimate that is reserved, the charge that is settled and the caps
that are shown are all ticks.

The guard is the important half. A clip that would cost more than the
operator allows is refused before it is sent, not after it is paid for.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable

#: The qualities a clip may be made in, and the model behind each one.
#: The key is the name the studio uses; the value is the name the
#: provider knows.
VIDEO_QUALITIES: dict[str, str] = {
    "lite": "grok-imagine-video-1.5-lite",
    "standard": "grok-imagine-video-1.5",
}

#: How many ticks of the provider's meter make one dollar.
TICKS_PER_USD = 10_000_000_000

#: What a second of a clip costs, per quality and per resolution. The
#: rates are in ticks, and they are whole numbers.
VIDEO_TICKS_PER_SECOND: dict[str, dict[str, int]] = {
    "lite": {"480p": 200_000_000, "720p": 400_000_000},
    "standard": {"480p": 800_000_000, "720p": 1_400_000_000, "1080p": 2_500_000_000},
}

#: What one picture costs, in ticks.
IMAGE_FIXED_TICKS = 400_000_000

#: The length a clip has when the operator says nothing.
DEFAULT_VIDEO_DURATION_S = 4

#: The resolution a clip has when the operator says nothing.
DEFAULT_VIDEO_RESOLUTION = "480p"

#: The quality a clip has when the operator says nothing.
DEFAULT_VIDEO_QUALITY = "lite"

#: The service the shipped caps are about.
DEFAULT_PROVIDER_ID = "xai_grok"

#: The service whose video edits carry media in the request.
VENICE_PROVIDER_ID = "venice"

#: The most one job of a service may cost, when the operator says
#: nothing: fifty cents.
DEFAULT_PROVIDER_JOB_CAP_TICKS = 5_000_000_000

#: Venice video edits carry media in the request and may cost more than
#: the default Grok clip. Recast is about $1.80, so its shipped ceiling is
#: four dollars.
DEFAULT_VENICE_JOB_CAP_TICKS = 40_000_000_000

#: The most a service may cost in one month, when the operator says
#: nothing: five dollars.
DEFAULT_PROVIDER_MONTH_CAP_TICKS = 50_000_000_000

#: The most the cloud may cost in one month, when the operator says
#: nothing: ten dollars.
DEFAULT_GLOBAL_MONTH_CAP_TICKS = 100_000_000_000


def usd_to_ticks(value: float | int | str | None) -> int:
    """A number of dollars, as the ticks it is worth.

    The number is read as a decimal text, so that the money is never
    rounded twice on its way to the ledger.
    """

    try:
        amount = Decimal(str(0 if value is None else value))
    except (ArithmeticError, ValueError):
        return 0
    return int(
        (amount * Decimal(TICKS_PER_USD)).to_integral_value(rounding=ROUND_HALF_UP)
    )


def ticks_to_decimal(ticks: int | None, places: int = 2) -> str:
    """What the provider's meter says, as a decimal string.

    The string is what travels: a JSON float never carries money.
    """

    try:
        value = int(ticks or 0)
    except (TypeError, ValueError):
        value = 0
    if value < 0:
        value = 0
    places = max(0, min(6, int(places)))
    step = Decimal(1).scaleb(-places)
    amount = (Decimal(value) / Decimal(TICKS_PER_USD)).quantize(
        step, rounding=ROUND_HALF_UP
    )
    return format(amount, "f")


def ticks_to_usd(ticks: int | None) -> float:
    """What the provider's meter says, as the dollars it is worth.

    Only for the numbers that older clients read: the money itself is
    counted in ticks everywhere else.
    """

    return float(ticks_to_decimal(ticks))


def ticks_per_second(quality: str | None, resolution: str | None) -> int:
    """What a second of a clip of this quality and resolution costs.

    Zero when the pair is not one the provider takes: an unknown pair is
    never priced as if it were free, it is simply not priced at all.
    """

    rates = VIDEO_TICKS_PER_SECOND.get(str(quality or ""), {})
    return int(rates.get(str(resolution or ""), 0))








def default_job_cap_ticks(provider: str) -> int:
    """The cap of one job of a service, when the operator has not said.

    A service that edits clips with media in the request may cost more
    than a clip that is made from words alone, and its shipped ceiling
    is higher.
    """

    if str(provider) == VENICE_PROVIDER_ID:
        return DEFAULT_VENICE_JOB_CAP_TICKS
    return DEFAULT_PROVIDER_JOB_CAP_TICKS


def resolved_caps(
    spend: object, priced: Iterable[str] | None = None
) -> tuple[dict[str, int], dict[str, int], int]:
    """The caps the operator has, with the shipped ones filled in.

    The old limit of one clip was turned into the cap of one job of the
    service when it was read, so the caps that are stored are the one
    authority. Every service that has a price gets a cap of one job and
    a cap of a month, whether the operator has said anything about them
    or not: a cap that is not shown may not be there.

    The three answers are: the cap of one job by service, the cap of a
    month by service, and the cap of a month for the cloud.
    """

    per_job: dict[str, int] = {}
    per_month: dict[str, int] = {}
    global_cap = 0
    stored_job = getattr(spend, "provider_job_cap_ticks", None)
    stored_month = getattr(spend, "provider_month_cap_ticks", None)
    stored_global = getattr(spend, "global_month_cap_ticks", None)
    if isinstance(stored_job, dict):
        per_job = {str(key): int(value) for key, value in stored_job.items()}
    if isinstance(stored_month, dict):
        per_month = {str(key): int(value) for key, value in stored_month.items()}
    if stored_global is not None:
        try:
            global_cap = int(stored_global)
        except (TypeError, ValueError):
            global_cap = 0
    for provider in priced or ():
        name = str(provider)
        if name not in per_job:
            per_job[name] = default_job_cap_ticks(name)
        if name not in per_month:
            per_month[name] = DEFAULT_PROVIDER_MONTH_CAP_TICKS
    if DEFAULT_PROVIDER_ID not in per_job:
        # The old limit of one clip became the cap of one job when it was
        # read; the shipped cap stands when there is none.
        per_job[DEFAULT_PROVIDER_ID] = DEFAULT_PROVIDER_JOB_CAP_TICKS
    if VENICE_PROVIDER_ID not in per_job:
        per_job[VENICE_PROVIDER_ID] = DEFAULT_VENICE_JOB_CAP_TICKS
    if DEFAULT_PROVIDER_ID not in per_month:
        per_month[DEFAULT_PROVIDER_ID] = DEFAULT_PROVIDER_MONTH_CAP_TICKS
    if global_cap <= 0:
        global_cap = DEFAULT_GLOBAL_MONTH_CAP_TICKS
    return per_job, per_month, global_cap
