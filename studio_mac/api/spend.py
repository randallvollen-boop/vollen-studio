"""What this Mac may spend on the cloud, and what it has spent.

* GET   /api/spend — the limit, the estimates and the month's total.
* PATCH /api/spend — the limit the operator changed.

The estimates come from one table, in ``studio_mac.video_costs``: the
screen and the guard read the same numbers, so they never disagree about
the same clip. The numbers are estimates, not a price list, and the
provider may change its prices at any time.
"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request

from studio_mac.api.preferences import merge_spend, read_preferences, save_spend
from studio_mac.models import SpendPublic, SpendUpdate
from studio_mac.video_costs import (
    DEFAULT_PROVIDER_ID,
    resolved_caps,
    ticks_to_decimal,
    ticks_to_usd,
)

router = APIRouter()


def spend_public(app) -> SpendPublic:
    """The limit, the estimates and what the cloud has cost this month."""

    preferences = read_preferences(app.state.db)
    per_job, per_month, global_cap = resolved_caps(
        preferences.spend, app.state.registry.priced_ids()
    )
    timezone_name = preferences.spend.operator_timezone
    month_key = datetime.now(timezone.utc).astimezone(
        ZoneInfo(timezone_name)
    ).strftime("%Y-%m")
    by_connector: dict[str, int] = {}
    total = app.state.cost_ledger.spend_since(
        provider=None, month_key=month_key
    )
    for spec in app.state.registry.public_specs():
        spent = app.state.cost_ledger.spend_since(
            provider=spec.id, month_key=month_key
        )
        if spent <= 0:
            continue
        by_connector[spec.id] = spent
    return SpendPublic(
        max_video_usd=ticks_to_usd(per_job.get(DEFAULT_PROVIDER_ID, 0)),
        provider_job_cap_ticks=per_job,
        provider_month_cap_ticks=per_month,
        global_month_cap_ticks=global_cap,
        provider_job_cap_display={
            key: ticks_to_decimal(value) for key, value in per_job.items()
        },
        provider_month_cap_display={
            key: ticks_to_decimal(value) for key, value in per_month.items()
        },
        global_month_cap_display=ticks_to_decimal(global_cap),
        month_total_ticks=total,
        month_total_display=ticks_to_decimal(total),
        by_connector_ticks=by_connector,
        by_connector_display={
            key: ticks_to_decimal(value) for key, value in by_connector.items()
        },
        operator_timezone=timezone_name,
    )


@router.get("/api/spend", response_model=SpendPublic)
async def spend(request: Request) -> SpendPublic:
    """What this Mac may spend, and what it has spent this month."""

    return spend_public(request.app)


@router.patch("/api/spend", response_model=SpendPublic)
async def patch_spend(payload: SpendUpdate, request: Request) -> SpendPublic:
    """Change the most one clip may cost.

    The limit is kept with the operator's own settings, and it is used at
    once: a clip that would cost more is refused from now on, without a
    restart.
    """

    conn = request.app.state.db
    preferences = read_preferences(conn)
    if payload.model_dump(exclude_none=True):
        save_spend(conn, merge_spend(preferences.spend, payload))
    return spend_public(request.app)
