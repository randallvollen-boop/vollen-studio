"""Run the cards of one recipe in order."""

from __future__ import annotations

import asyncio
from datetime import timedelta, timezone
from typing import Any

from pydantic import ValidationError

from studio_mac.api.assets import save_job_to_assets
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.models import (
    TERMINAL_JOB_STATES,
    AssetKind,
    JobInput,
    JobInputSource,
    JobState,
    JobSubmitRequest,
    RecipeCard,
    card_job_fields,
    preflight_recipe,
    request_problem,
    validate_recipe,
)
from studio_mac.repositories import (
    AssetsRepository,
    JobRecord,
    JobsRepository,
    RecipesRepository,
)
from studio_mac.runner import ACTIVE_STATES, JobRunner


class RecipeDriver:
    """The one sequential task allowed for each recipe."""

    def __init__(
        self,
        *,
        app: Any,
        recipes: RecipesRepository,
        jobs: JobsRepository,
        assets: AssetsRepository,
        runner: JobRunner,
        poll_interval_s: float = 1.0,
    ) -> None:
        self._app = app
        self._recipes = recipes
        self._jobs = jobs
        self._assets = assets
        self._runner = runner
        self._poll_interval_s = poll_interval_s
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def is_running(self, recipe_id: str) -> bool:
        task = self._tasks.get(recipe_id)
        return task is not None and not task.done()

    async def start(
        self,
        recipe_id: str,
        from_card_id: str | None = None,
        *,
        consent: bool = False,
    ) -> bool:
        """Reset the requested tail and begin its first card.

        It says whether a card was sent. A recipe that waits after its last
        card only forgets the wait and sends nothing.
        """

        if self.is_running(recipe_id):
            raise StudioMacError(
                "recipe_running", "That recipe is already running.", status=409
            )
        record = self._recipes.get(recipe_id)
        if record is None:
            raise StudioMacError(
                "recipe_not_found", friendly_message("recipe_not_found"), status=404
            )
        cards = [RecipeCard.model_validate(card) for card in record.document["cards"]]
        paused_id = record.document.get("paused_after_card_id")
        start_index = self._start_index(
            cards, from_card_id, paused_id
        )
        if start_index >= len(cards):
            # The recipe waits after its last card: it forgets the wait and
            # sends nothing.
            self._recipes.set_recipe_pause(recipe_id, None)
            self._recipes.set_paused_after_restart(recipe_id, False)
            return False
        # A draft may be saved half built; a run needs every card filled.
        validate_recipe(cards, complete=True)
        problems = preflight_recipe(self._app, cards[start_index:])
        if problems:
            raise StudioMacError(
                "recipe_invalid", "\n".join(problems), status=422, public=True
            )
        previous_outputs = {
            card.card_id: card.output for card in cards[start_index:] if card.output
        }
        self._recipes.reset_cards(
            recipe_id, [card.card_id for card in cards[start_index:]]
        )
        self._recipes.set_recipe_pause(recipe_id, None)
        self._recipes.set_paused_after_restart(recipe_id, False)
        task = asyncio.create_task(
            self._run(
                recipe_id,
                start_card_id=cards[start_index].card_id,
                previous_outputs=previous_outputs,
                consent=consent,
            )
        )
        self._keep_task(recipe_id, task)
        return True

    def start_index(self, recipe_id: str, from_card_id: str | None) -> int:
        """Where a run would begin.

        It is the card that was asked for, the card after the one the recipe
        waits at, or the first card that is not done.
        """

        record = self._recipes.get(recipe_id)
        if record is None:
            raise StudioMacError(
                "recipe_not_found", friendly_message("recipe_not_found"), status=404
            )
        cards = [RecipeCard.model_validate(card) for card in record.document["cards"]]
        return self._start_index(
            cards, from_card_id, record.document.get("paused_after_card_id")
        )

    async def stop(self, recipe_id: str) -> None:
        """Stop the recipe and the job of its current card."""

        task = self._tasks.get(recipe_id)
        if task is None or task.done():
            return
        record = self._recipes.get(recipe_id)
        making = self._making_card(record)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        if making is None:
            return
        job = self._job_for_card(recipe_id, making)
        if job is not None and job.state in ACTIVE_STATES:
            try:
                await self._runner.cancel(job.job_id)
            except StudioMacError:
                pass
        self._recipes.set_card_runtime(
            recipe_id, making.card_id, status="failed", error="Stopped."
        )

    async def reconcile(self) -> None:
        """Read interrupted cards without ever submitting another job."""

        for recipe in self._recipes.list():
            cards = [
                RecipeCard.model_validate(card)
                for card in recipe.document.get("cards") or []
            ]
            making = [card for card in cards if card.status == "making"]
            if not making:
                continue
            self._recipes.set_paused_after_restart(recipe.recipe_id, True)
            watched: tuple[RecipeCard, JobRecord] | None = None
            for card in making:
                job = self._job_for_card(recipe.recipe_id, card)
                if job is None:
                    self._recipes.set_card_runtime(
                        recipe.recipe_id,
                        card.card_id,
                        status="waiting",
                        job_id=None,
                        output=None,
                        error=None,
                    )
                elif job.state in TERMINAL_JOB_STATES:
                    self._record_terminal(
                        recipe.recipe_id, card.card_id, job, pause=card.pause_after
                    )
                elif watched is None:
                    if card.job_id != job.job_id:
                        self._recipes.set_card_runtime(
                            recipe.recipe_id, card.card_id, job_id=job.job_id
                        )
                    watched = (card, job)
            if watched is not None:
                card, job = watched
                task = asyncio.create_task(
                    self._watch_only(recipe.recipe_id, card.card_id, job.job_id)
                )
                self._keep_task(recipe.recipe_id, task)

    async def shutdown(self) -> None:
        tasks = [task for task in self._tasks.values() if not task.done()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()

    def _keep_task(self, recipe_id: str, task: asyncio.Task[None]) -> None:
        self._tasks[recipe_id] = task

        def finished(done: asyncio.Task[None]) -> None:
            if self._tasks.get(recipe_id) is done:
                self._tasks.pop(recipe_id, None)

        task.add_done_callback(finished)

    @staticmethod
    def _start_index(
        cards: list[RecipeCard],
        from_card_id: str | None,
        paused_after_card_id: str | None = None,
    ) -> int:
        if from_card_id is not None:
            for index, card in enumerate(cards):
                if card.card_id == from_card_id:
                    return index
            raise StudioMacError(
                "recipe_invalid",
                f"Card {from_card_id}: is not in this recipe",
                status=422,
                public=True,
            )
        if paused_after_card_id is not None:
            # The recipe waits for the operator: it goes on at the card after
            # the one it waits at, done or not.
            for index, card in enumerate(cards):
                if card.card_id == paused_after_card_id:
                    return index + 1
        for index, card in enumerate(cards):
            if card.status != "done":
                return index
        return 0

    async def _run(
        self,
        recipe_id: str,
        *,
        start_card_id: str,
        previous_outputs: dict[str, dict[str, Any]],
        consent: bool,
    ) -> None:
        record = self._recipes.get(recipe_id)
        if record is None:
            return
        cards = [RecipeCard.model_validate(card) for card in record.document["cards"]]
        start_index = next(
            index for index, card in enumerate(cards) if card.card_id == start_card_id
        )
        for card in cards[start_index:]:
            try:
                if card.type == "save":
                    if self._run_save(
                        recipe_id, card, previous_outputs.get(card.card_id)
                    ):
                        return
                    continue
                request = self._job_request(recipe_id, card, consent=consent)
                # The card says it is making BEFORE the job exists: a stop or
                # a crash in between finds the job by its link, made after
                # this moment, and never sends the card a second time.
                self._recipes.set_card_runtime(
                    recipe_id,
                    card.card_id,
                    status="making",
                    job_id=None,
                    output=None,
                    error=None,
                    started_at=self._runner.now().isoformat(),
                )
                job = await self._runner.submit(
                    request, recipe_card=f"{recipe_id}:{card.card_id}"
                )
                self._recipes.set_card_runtime(
                    recipe_id,
                    card.card_id,
                    status="making",
                    job_id=job.job_id,
                    output=None,
                    error=None,
                )
                terminal = await self._wait_for_job(job.job_id)
                if terminal.state is not JobState.COMPLETED:
                    self._record_terminal(recipe_id, card.card_id, terminal)
                    return
                if self._record_terminal(
                    recipe_id, card.card_id, terminal, pause=card.pause_after
                ):
                    # The card asks to wait: the recipe stops here, so the
                    # operator can choose which result the cards after it use.
                    return
            except asyncio.CancelledError:
                raise
            except StudioMacError as exc:
                message = exc.message if exc.public else friendly_message(exc.code)
                self._recipes.set_card_runtime(
                    recipe_id, card.card_id, status="failed", error=message
                )
                return
            except Exception:
                self._recipes.set_card_runtime(
                    recipe_id,
                    card.card_id,
                    status="failed",
                    error=friendly_message("internal_error"),
                )
                return

    def _job_request(
        self, recipe_id: str, card: RecipeCard, *, consent: bool
    ) -> JobSubmitRequest:
        data = card_job_fields(card)
        data["inputs"] = [self._job_input(recipe_id, item) for item in card.inputs]
        # A picture made with pictures is an edit: a t2i job ignores them.
        if card.type == "picture" and data["inputs"] and data.get("capability") == "t2i":
            data["capability"] = "edit"
        data["offbox_consent"] = consent
        try:
            return JobSubmitRequest.model_validate(data)
        except ValidationError as exc:
            # A card's request is checked when it is saved; anything that still
            # slips through is said on the card in plain words.
            raise StudioMacError(
                "recipe_invalid",
                f"Card {card.card_id}: {request_problem(exc.errors())}",
                status=422,
                public=True,
            ) from None

    def _job_input(self, recipe_id: str, item: Any) -> JobInput:
        if item.from_card is None:
            return JobInput.model_validate(
                {
                    "role": item.role,
                    "source": item.source,
                    "id": item.id,
                    "artifact_id": item.artifact_id,
                    "ordinal": item.ordinal,
                }
            )
        record = self._recipes.get(recipe_id)
        if record is None:
            raise StudioMacError(
                "recipe_not_found", friendly_message("recipe_not_found"), status=404
            )
        source = next(
            (
                RecipeCard.model_validate(card)
                for card in record.document["cards"]
                if card.get("card_id") == item.from_card
            ),
            None,
        )
        if source is None or source.output is None:
            raise StudioMacError(
                "recipe_invalid",
                f"Card {item.from_card}: has no output",
                status=422,
                public=True,
            )
        if source.type == "save":
            source_kind = JobInputSource.LIBRARY_ASSET
            source_id = source.output.get("asset_id")
        else:
            source_kind = JobInputSource.JOB_ARTIFACT
            source_id = source.output.get("job_id")
        if not source_id:
            raise StudioMacError(
                "recipe_invalid",
                f"Card {item.from_card}: has no output",
                status=422,
                public=True,
            )
        return JobInput(role=item.role, source=source_kind, id=str(source_id))

    def _run_save(
        self,
        recipe_id: str,
        card: RecipeCard,
        previous_output: dict[str, Any] | None,
    ) -> bool:
        """Keep a picture in the library. It says whether the recipe waits."""

        source_job_id = self._save_source_job(recipe_id, card)
        source = self._jobs.get(source_job_id)
        if source is None:
            raise StudioMacError(
                "job_not_found", friendly_message("job_not_found"), status=404
            )
        if source.hidden_private:
            raise StudioMacError(
                "invalid_request",
                "A Private picture cannot go to the library.",
                status=409,
                public=True,
            )
        output: dict[str, Any] | None = None
        # A pause ends the task that remembered the previous save. The take
        # history still holds it when Continue starts a new task.
        candidates = ([previous_output] if previous_output else []) + [
            take.output for take in reversed(card.takes)
        ]
        for candidate in candidates:
            if candidate.get("source_job_id") != source_job_id:
                continue
            asset = self._assets.get(str(candidate.get("asset_id") or ""))
            if asset is not None:
                base = str(card.library_name)
                numbered = asset.display_name.removeprefix(base + " ")
                same_name = asset.display_name == base or (
                    asset.display_name.startswith(base + " ") and numbered.isdecimal()
                )
                if asset.kind != AssetKind(str(card.library_kind)) or not same_name:
                    continue
                output = {"asset_id": asset.asset_id, "source_job_id": source_job_id}
                break
        if output is None:
            kind = AssetKind(str(card.library_kind))
            name = self._available_name(kind, str(card.library_name))
            asset = save_job_to_assets(
                self._app, source_job_id, kind=kind, name=name
            )
            output = {"asset_id": asset.asset_id, "source_job_id": source_job_id}
        take = {
            "take_id": str(output["asset_id"]),
            "job_id": None,
            "output": output,
            "completed_at": self._runner.now().isoformat(),
        }
        self._recipes.record_card_take(
            recipe_id, card.card_id, take, pause=card.pause_after
        )
        return card.pause_after

    def _save_source_job(self, recipe_id: str, card: RecipeCard) -> str:
        item = card.inputs[0]
        if item.from_card is None:
            if item.source is not JobInputSource.JOB_ARTIFACT or not item.id:
                raise StudioMacError(
                    "recipe_invalid",
                    f"Card {card.card_id}: needs a job picture",
                    status=422,
                    public=True,
                )
            return item.id
        record = self._recipes.get(recipe_id)
        source = next(
            (
                RecipeCard.model_validate(raw)
                for raw in (record.document["cards"] if record is not None else [])
                if raw.get("card_id") == item.from_card
            ),
            None,
        )
        job_id = (source.output or {}).get("job_id") if source is not None else None
        if not job_id:
            raise StudioMacError(
                "recipe_invalid",
                f"Card {item.from_card}: has no output",
                status=422,
                public=True,
            )
        return str(job_id)

    def _available_name(self, kind: AssetKind, base: str) -> str:
        if self._assets.find_by_name(kind, base) is None:
            return base
        number = 2
        while True:
            suffix = f" {number}"
            candidate = f"{base[: 60 - len(suffix)]}{suffix}"
            if self._assets.find_by_name(kind, candidate) is None:
                return candidate
            number += 1

    async def _wait_for_job(self, job_id: str) -> JobRecord:
        while True:
            record = self._jobs.get(job_id)
            if record is None:
                raise StudioMacError(
                    "job_not_found", friendly_message("job_not_found"), status=404
                )
            if record.state in TERMINAL_JOB_STATES:
                return record
            await asyncio.sleep(self._poll_interval_s)

    async def _watch_only(
        self, recipe_id: str, card_id: str, job_id: str
    ) -> None:
        try:
            terminal = await self._wait_for_job(job_id)
            card = self._card_of(recipe_id, card_id)
            self._record_terminal(
                recipe_id, card_id, terminal, pause=bool(card and card.pause_after)
            )
        except asyncio.CancelledError:
            raise
        except StudioMacError:
            self._recipes.set_card_runtime(
                recipe_id, card_id, status="waiting", job_id=None
            )

    def _record_terminal(
        self,
        recipe_id: str,
        card_id: str,
        job: JobRecord,
        *,
        pause: bool = False,
    ) -> bool:
        """Write the end of a job. It says whether the recipe waits now."""

        if job.state is JobState.COMPLETED:
            take = {
                "take_id": job.job_id,
                "job_id": job.job_id,
                "output": {"job_id": job.job_id},
                "completed_at": (job.completed_at or self._runner.now()).isoformat(),
            }
            self._recipes.record_card_take(recipe_id, card_id, take, pause=pause)
            return pause
        message = job.error_message
        if not message:
            message = (
                "That job was cancelled."
                if job.state is JobState.CANCELLED
                else friendly_message(job.error_code or "internal_error")
            )
        self._recipes.set_card_runtime(
            recipe_id,
            card_id,
            status="failed",
            job_id=job.job_id,
            output=None,
            error=message,
        )
        return False

    @staticmethod
    def _making_card(record: Any) -> RecipeCard | None:
        if record is None:
            return None
        return next(
            (
                RecipeCard.model_validate(card)
                for card in record.document.get("cards") or []
                if card.get("status") == "making"
            ),
            None,
        )

    def _card_of(self, recipe_id: str, card_id: str) -> RecipeCard | None:
        """One card of a recipe, as it is now."""

        record = self._recipes.get(recipe_id)
        if record is None:
            return None
        return next(
            (
                RecipeCard.model_validate(card)
                for card in record.document.get("cards") or []
                if card.get("card_id") == card_id
            ),
            None,
        )

    def _job_for_card(self, recipe_id: str, card: RecipeCard) -> JobRecord | None:
        if card.job_id:
            job = self._jobs.get(card.job_id)
            if job is not None:
                return job
        if card.started_at is None:
            return None
        job = self._jobs.find_by_recipe_card(f"{recipe_id}:{card.card_id}")
        # A job of an earlier run of the same card is not this run's job.
        started = card.started_at
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        if job is None or job.created_at < started - timedelta(seconds=1):
            return None
        return job
