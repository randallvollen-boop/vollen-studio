"""The operator's preferences, kept on this Mac so every device sees them.

* GET   /api/preferences — the stored values over the shipped defaults.
* PUT   /api/preferences — replace a part of them.
* PATCH /api/preferences — change the fields that are named, field by field.

The shipped defaults are what a fresh install shows; an operator changes
them in Settings.

Six things are stored here, each under its own key: the Quick Create
sections that start open, the Advisor (the prompt helper that runs on
the cloud model), the one default a new picture starts from (with the
way pose pictures are made), the page size of the gallery, the
operator's expression library and the operator's word poses.

One more thing is stored here: how far the express setup has come, and
whether it is done. It is one small marker, so that the walkthrough may
be picked up again after a restart and may be left out when it is
finished.

And one more after that: how far the first-run tutorial has come. It
keeps what each library held when the tutorial started, so that a step
may be told apart from a thing that was already there, and it keeps the
steps the operator skipped.

And one more after that: the one default a new clip starts from - the
service that makes it, the model, the mode, the length, the resolution
and the sound. It is one default, so that every device starts its next
clip the same way.

And one more after that: the time zone of the operator. The times of the
jobs and of the gallery are told in it, so that they read as the times
the operator knows.

And one more after that: whether a Private picture carries its mark to
the results made from it. The shipped answer is yes, so that a result of
a Private picture is Private as well.

Three of those are no longer choices of the operator: the Quick Create
sections are remembered by the browser, the page size of the gallery is
fixed at thirty, and a pose picture is always the mannequin. A client
that still sends them is not refused - the values are accepted and
ignored, so that an older browser keeps working.
"""

from __future__ import annotations

import json
from typing import Any, Sequence
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from pydantic import BaseModel, ValidationError

from studio_mac import pose_maker
from studio_mac import provider_models
from studio_mac.advisor import model_for_provider
from studio_mac.covers import (
    COVER_KIND_EXPRESSION,
    COVER_KIND_WORD_POSE,
    prune_cover_links,
)
from studio_mac.custom_chat import CustomChat, clean_base_url
from studio_mac.db import transaction, utc_now
from studio_mac.errors import StudioMacError, friendly_message
from studio_mac.families import advisor_rule_keys
from studio_mac.models import (
    AgentPreferences,
    AdvisorPatch,
    AdvisorPreferences,
    CreateSectionsOpen,
    CustomChatPreferences,
    DEFAULT_TIME_ZONE,
    DescribePreferences,
    DefaultsPatch,
    DefaultsPreferences,
    ExpressSetupPreferences,
    ExpressionPreferences,
    GalleryPreferences,
    MODEL_ID,
    Preferences,
    PreferencesPatch,
    PreferencesUpdate,
    RunOnByScreenPatch,
    RunOnByScreenPreferences,
    SERVICE_ID,
    SpendPreferences,
    SpendUpdate,
    TutorialPreferences,
    VideoDefaultsPatch,
    VideoDefaultsPreferences,
    WordPosePreferences,
)
from studio_mac.pose_maker import POSE_MAKER_METHOD
from studio_mac.providers.schema import ProviderDefinition
from studio_mac.video_costs import DEFAULT_PROVIDER_ID, usd_to_ticks

router = APIRouter()

#: The key the Quick Create sections are stored under.
SECTIONS_KEY = "create_sections_open"

#: The key the Advisor settings are stored under.
ADVISOR_KEY = "advisor"

#: The key the Describe provider and model are stored under.
DESCRIBE_KEY = "describe"

#: The key the custom service is stored under.
CUSTOM_CHAT_KEY = "custom_chat"

#: The key the default engine, size and fast mode are stored under.
DEFAULTS_KEY = "defaults"

#: The key the default service, model, length and sound of a new clip are
#: stored under.
VIDEO_DEFAULTS_KEY = "video_defaults"

#: The key the service each making screen opens on is stored under.
RUN_ON_BY_SCREEN_KEY = "run_on_by_screen"

#: The key the gallery settings are stored under.
GALLERY_KEY = "gallery"

#: The key the expression library is stored under.
EXPRESSIONS_KEY = "expressions"

#: The key the word poses are stored under.
WORD_POSES_KEY = "word_poses"

#: The key the spend limit is stored under.
SPEND_KEY = "spend"

#: The key the express setup is stored under.
EXPRESS_SETUP_KEY = "express_setup"

#: The key the first-run tutorial is stored under.
TUTORIAL_KEY = "tutorial"

#: The key the chosen models of the services are stored under.
SERVICE_MODELS_KEY = "service_models"

#: The key the hidden shipped starters are stored under.
HIDDEN_STARTERS_KEY = "hidden_starters"

#: The key the Agent panel's provider and model are stored under.
AGENT_KEY = "agent"

#: The key the time zone of the operator is stored under.
TIME_ZONE_KEY = "time_zone"

#: The key the answer to "does a Private input carry to its edits" is
#: stored under.
PRIVATE_CARRIES_TO_EDITS_KEY = "private_carries_to_edits"

#: The single map of administrator prompt replacements.
PROMPT_OVERRIDES_KEY = "prompt_overrides"

def _stored_json(conn, key: str) -> object | None:
    """The JSON value stored under a key, or None."""

    row = conn.execute(
        "SELECT value_json FROM preferences WHERE key = ?", (key,)
    ).fetchone()
    if row is None:
        return None
    try:
        return json.loads(row[0])
    except ValueError:
        return None


def _valid_stored_fields(
    schema: type[BaseModel], stored: dict[str, Any], *, skip: set[str] | None = None
) -> dict[str, Any]:
    """The individually valid fields from a stored preference document."""

    skipped = skip or set()
    values: dict[str, Any] = {}
    for name in schema.model_fields:
        if name in skipped or name not in stored:
            continue
        try:
            schema(**{name: stored[name]})
        except ValidationError:
            continue
        values[name] = stored[name]
    return values


def _legacy_prompt_overrides(conn) -> dict[str, str]:
    """The old Advisor fields, carried forward on the first prompt edit."""

    advisor = _read_advisor(conn, _read_custom_chat(conn))
    values = {
        "advisor.rules": advisor.rules,
        "advisor.picture_rules": advisor.picture_rules,
        "advisor.advanced": advisor.advanced_rules,
        "advisor.model.qwen21": advisor.family_rules.get("model_rules", ""),
        "advisor.model.flux2_klein": advisor.family_rules.get("flux_model_rules", ""),
        "advisor.model.krea2": advisor.family_rules.get("krea_model_rules", ""),
    }
    return {key: value for key, value in values.items() if isinstance(value, str) and value.strip()}


def read_prompt_overrides(conn) -> dict[str, str]:
    """Read the catalog map, or bridge settings written by older builds."""

    stored = _stored_json(conn, PROMPT_OVERRIDES_KEY)
    if isinstance(stored, dict):
        return {key: value for key, value in stored.items()
                if isinstance(key, str) and isinstance(value, str) and value.strip()}
    return _legacy_prompt_overrides(conn)


def write_prompt_overrides(conn, changes: dict[str, str], *, max_bytes: int) -> dict[str, str]:
    """Merge changes atomically, migrating legacy Advisor text on first save."""

    stored = _stored_json(conn, PROMPT_OVERRIDES_KEY)
    values = read_prompt_overrides(conn) if isinstance(stored, dict) else _legacy_prompt_overrides(conn)
    from studio_mac.editable_prompts import default_prompt
    for key, text in changes.items():
        if not text.strip() or text == default_prompt(key):
            values.pop(key, None)
        else:
            values[key] = text
    encoded = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > max_bytes:
        raise StudioMacError("invalid_request", "The prompt settings are too large.", status=422)
    with transaction(conn):
        _store(conn, PROMPT_OVERRIDES_KEY, encoded)
    return values


def _read_sections(conn) -> CreateSectionsOpen:
    """The stored sections, or the shipped defaults."""

    stored = _stored_json(conn, SECTIONS_KEY)
    sections = CreateSectionsOpen()
    if isinstance(stored, dict):
        known = {k: v for k, v in stored.items()
                 if k in CreateSectionsOpen.model_fields and isinstance(v, bool)}
        sections = CreateSectionsOpen(**known)
    return sections


def _family_rules_of(stored: dict[str, Any]) -> dict[str, str]:
    """The texts of the families the Mac holds, in the mapping.

    A Mac that was set up before the mapping held one text per family
    under the name of that family. Those texts are read into the
    mapping, so that an upgrade never loses what the operator wrote:
    the preferences JSON may still hold the old keys.
    """

    known = set(advisor_rule_keys())
    rules: dict[str, str] = {}
    stored_rules = stored.get("family_rules")
    if isinstance(stored_rules, dict):
        for key, text in stored_rules.items():
            if isinstance(key, str) and isinstance(text, str) and key in known:
                rules[key] = text
    for key in advisor_rule_keys():
        text = stored.get(key)
        if isinstance(text, str) and text.strip():
            rules.setdefault(key, text)
    return rules


#: The model a Mac falls back to when a provider has none of its own.
DEFAULT_MODEL = AdvisorPreferences().model


def _model_of(provider: str, model: str, custom: CustomChat | None) -> str:
    """The model that belongs with a provider, and never an empty one.

    A setting never holds an empty model: a Mac without a model of its
    own would have nothing to ask. The custom service has no models of
    its own until its models were read, and the operator's own choice
    stands until then.
    """

    found = model_for_provider(provider, model, custom=custom)
    return found or str(model or "") or DEFAULT_MODEL


def _read_advisor(conn, custom: CustomChatPreferences) -> AdvisorPreferences:
    """The stored Advisor settings, or the shipped defaults.

    A damaged value falls back to the defaults, and one damaged field does
    not take the rest of the settings with it.
    """

    stored = _stored_json(conn, ADVISOR_KEY)
    if not isinstance(stored, dict):
        return AdvisorPreferences()
    values = _valid_stored_fields(AdvisorPreferences, stored, skip={"family_rules"})
    values["family_rules"] = _family_rules_of(stored)
    provider = str(values.get("provider") or AdvisorPreferences().provider)
    values["model"] = _model_of(
        provider, str(values.get("model") or ""), _service_of(custom)
    )
    return AdvisorPreferences(**values)


def _read_describe(conn, custom: CustomChatPreferences) -> DescribePreferences:
    """The saved Describe choice, or the service existing Macs used."""

    stored = _stored_json(conn, DESCRIBE_KEY)
    if not isinstance(stored, dict):
        return DescribePreferences()
    values = _valid_stored_fields(DescribePreferences, stored)
    provider = str(values.get("provider") or DescribePreferences().provider)
    values["model"] = _model_of(
        provider, str(values.get("model") or ""), _service_of(custom)
    )
    return DescribePreferences(**values)


def _read_custom_chat(conn) -> CustomChatPreferences:
    """The custom service, or none.

    A damaged value falls back to the shipped one: no address and no
    models, so that the custom service is simply not set up.
    """

    stored = _stored_json(conn, CUSTOM_CHAT_KEY)
    if not isinstance(stored, dict):
        return CustomChatPreferences()
    values = _valid_stored_fields(CustomChatPreferences, stored)
    return CustomChatPreferences(**values)


def _custom_service(conn) -> CustomChat:
    """The custom service, as the Advisor and Describe see it."""

    return _service_of(_read_custom_chat(conn))


def _service_of(stored: CustomChatPreferences) -> CustomChat:
    """The custom service, as the Advisor and Describe see it."""

    return CustomChat(
        base_url=stored.base_url,
        models=tuple(stored.models_cached),
    )


def save_custom_chat(conn, chat: CustomChatPreferences) -> None:
    """The custom service, written under its own key.

    The address and the models the service published are kept together:
    the screen shows the models as chips, and the Mac asks the service
    for them again when the operator asks for them.
    """

    with transaction(conn):
        _store(conn, CUSTOM_CHAT_KEY, chat.model_dump_json())


def _clean_address(text: str) -> str:
    """The address of the custom service, as it is kept.

    A plain http address that is not at home is refused here as well:
    the words of a prompt would travel in the clear.
    """

    try:
        return clean_base_url(str(text or ""))
    except ValueError as exc:
        raise StudioMacError("invalid_request", str(exc), status=422) from exc


def _read_defaults(conn) -> DefaultsPreferences:
    """The stored defaults, or the shipped defaults.

    A stored value that is no longer allowed falls back to the shipped
    one, so that an old install never refuses to start.
    """

    stored = _stored_json(conn, DEFAULTS_KEY)
    if not isinstance(stored, dict):
        return DefaultsPreferences()
    values = _valid_stored_fields(DefaultsPreferences, stored)
    # A method that does not exist yet is never read back: the stick
    # figure is refused when it is written, and the shipped method stands
    # in for one that was stored before it was refused.
    if values.get("pose_maker_method") != POSE_MAKER_METHOD:
        values["pose_maker_method"] = POSE_MAKER_METHOD
    return DefaultsPreferences(**values)


def _read_video_defaults(conn) -> VideoDefaultsPreferences:
    """The stored defaults of a new clip, or the shipped ones.

    A stored value that is no longer allowed falls back to the shipped
    one, so that an old install never refuses to start. A value that is
    no longer offered - a service that is gone, a model that no longer
    makes a clip - is kept as it is: the screen that reads it asks the
    Mac what is on offer and puts another choice in its place.
    """

    stored = _stored_json(conn, VIDEO_DEFAULTS_KEY)
    if not isinstance(stored, dict):
        return VideoDefaultsPreferences()
    values = _valid_stored_fields(VideoDefaultsPreferences, stored)
    return VideoDefaultsPreferences(**values)


def _read_run_on_by_screen(conn) -> RunOnByScreenPreferences:
    """The service each making screen opens on, or the shipped ones.

    A service that is not offered any more - one that was switched off
    or taken away - is kept as it is: the screen that reads it asks the
    Mac what is on offer and puts another choice in its place.
    """

    stored = _stored_json(conn, RUN_ON_BY_SCREEN_KEY)
    if not isinstance(stored, dict):
        return RunOnByScreenPreferences()
    values = _valid_stored_fields(RunOnByScreenPreferences, stored)
    return RunOnByScreenPreferences(**values)


def _check_pose_engine(engine: str | None, registry: Any) -> None:
    """Refuse a pose engine this Mac cannot honour.

    The engine is checked against the engines this Mac really publishes:
    one that is not here is refused, and so is one that may not run here.
    A setting never names an engine that would not make the picture: the
    picture is made with the engine that was chosen, or it is not made.
    """

    if not engine:
        return
    known = pose_maker.engine_by_id(pose_maker.edit_engines(registry), engine)
    if known is None:
        raise StudioMacError(
            "not_proven",
            "That engine is not known on this Mac.",
            status=422,
            field="pose_maker_engine",
        )
    if not pose_maker.engine_is_available(known):
        reason = getattr(known, "unavailable_reason", None)
        raise StudioMacError(
            "not_proven",
            str(reason) if reason else friendly_message("not_proven"),
            status=422,
            field="pose_maker_engine",
        )


def _check_pose_maker(defaults: DefaultsPreferences, registry: Any) -> None:
    """Refuse a pose maker setting this Mac cannot honour.

    The engine is checked: it must be one that this Mac really publishes
    and may run. The method is the mannequin - the stick figure needs a
    pose detector, and this Mac has none - and a client that still sends
    the old choice is not refused: the choice is ignored.
    """

    _check_pose_engine(defaults.pose_maker_engine, registry)


def _read_gallery(conn) -> GalleryPreferences:
    """The gallery settings: the shipped ones.

    The page size is not a choice of the operator any more: one page
    holds thirty pictures, and that is what every device shows. A stored
    value from an older install is read and left alone, and the shipped
    size is the one that is used.
    """

    return GalleryPreferences()


def _read_time_zone(conn) -> str:
    """The time zone the times are told in, or the shipped one.

    A stored value that is no longer a zone this Mac knows falls back to
    the shipped zone, so that an old install never refuses to start.
    """

    stored = _stored_json(conn, TIME_ZONE_KEY)
    if not isinstance(stored, str) or not stored.strip():
        return DEFAULT_TIME_ZONE
    try:
        ZoneInfo(stored)
    except Exception:  # noqa: BLE001 - any bad zone is the same
        return DEFAULT_TIME_ZONE
    return stored


def _read_private_carries_to_edits(conn) -> bool:
    """Whether a new result keeps the Private mark of its input.

    The shipped answer is yes: the mark is the safe answer. A stored
    value that is not a switch is not used, so that a damaged install
    never refuses to start.
    """

    stored = _stored_json(conn, PRIVATE_CARRIES_TO_EDITS_KEY)
    if isinstance(stored, bool):
        return stored
    return True


def _read_expressions(conn) -> ExpressionPreferences:
    """The stored expression library, or the shipped one.

    A stored value that is no longer allowed falls back to the shipped
    list, so that an old install never refuses to start.
    """

    stored = _stored_json(conn, EXPRESSIONS_KEY)
    if not isinstance(stored, dict):
        return ExpressionPreferences()
    try:
        return ExpressionPreferences(**stored)
    except ValidationError:
        return ExpressionPreferences()


def _read_word_poses(conn) -> WordPosePreferences:
    """The stored word poses, or the shipped ones.

    A stored value that is no longer allowed falls back to the shipped
    list, so that an old install never refuses to start.
    """

    stored = _stored_json(conn, WORD_POSES_KEY)
    if not isinstance(stored, dict):
        return WordPosePreferences()
    try:
        return WordPosePreferences(**stored)
    except ValidationError:
        return WordPosePreferences()


def _read_spend(conn) -> SpendPreferences:
    """The spend limit, or the shipped one.

    Every field is checked on its own: a damaged field keeps the last
    valid value it had, or the shipped one, and never takes the rest of
    the limits with it. A deliberately low cap is never raised by a
    damaged timezone or by one bad provider entry.

    The old one-clip limit in dollars is an input alias: the model
    turns it into the cap of one job of the service and drops it.
    """

    stored = _stored_json(conn, SPEND_KEY)
    if not isinstance(stored, dict):
        return SpendPreferences()
    values = _valid_stored_fields(SpendPreferences, stored)
    return SpendPreferences(**values)


def _install_has_work(conn) -> bool:
    """Whether this install has already made something.

    A Mac that was in use before the express setup existed is not a
    fresh install: the walkthrough has nothing to say to it, and it
    never opens by itself.
    """

    row = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()
    return bool(row and row[0])


def _read_express_setup(conn) -> ExpressSetupPreferences:
    """How far the express setup has come, and whether it is done.

    Nothing stored means the walkthrough never ran on this Mac. A Mac
    that has already made a job is an install that was in use before the
    walkthrough existed: it is done, and the walkthrough never opens by
    itself. A fresh install is not done, and starts at the first step.

    A damaged value falls back to the first step, and one damaged field
    does not take the rest of the settings with it.
    """

    row = conn.execute(
        "SELECT value_json FROM preferences WHERE key = ?", (EXPRESS_SETUP_KEY,)
    ).fetchone()
    if row is None:
        # Nothing was ever stored here.
        if _install_has_work(conn):
            return ExpressSetupPreferences(done=True, current_step=1)
        return ExpressSetupPreferences()
    try:
        stored = json.loads(row[0])
    except ValueError:
        stored = None
    if not isinstance(stored, dict):
        return ExpressSetupPreferences()
    values = _valid_stored_fields(ExpressSetupPreferences, stored)
    return ExpressSetupPreferences(**values)


def _read_tutorial(conn) -> TutorialPreferences:
    """How far the first-run tutorial has come, and whether it is done.

    Nothing stored means the tutorial never ran on this Mac. A Mac that
    has already made a job is an install that was in use before the
    tutorial existed: it is done, and the tutorial never opens by itself.
    A fresh install is not done, and starts at the first step.

    A damaged value falls back to the first step, and one damaged field
    does not take the rest of the settings with it.
    """

    row = conn.execute(
        "SELECT value_json FROM preferences WHERE key = ?", (TUTORIAL_KEY,)
    ).fetchone()
    if row is None:
        # Nothing was ever stored here.
        if _install_has_work(conn):
            return TutorialPreferences(done=True, current_step=1)
        return TutorialPreferences()
    try:
        stored = json.loads(row[0])
    except ValueError:
        stored = None
    if not isinstance(stored, dict):
        return TutorialPreferences()
    values = _valid_stored_fields(TutorialPreferences, stored)
    return TutorialPreferences(**values)


def _read_service_models(conn) -> dict[str, list[str]]:
    """The models the operator has chosen for each service.

    Nothing stored means nothing chosen: every service then shows what
    it has. A damaged value falls back to that, and a service that was
    named with a damaged list keeps no model of it. A name that is not a
    service name, or a model that is not a model name, is left out: a
    damaged entry never stops the rest of the settings from being read.
    """

    stored = _stored_json(conn, SERVICE_MODELS_KEY)
    if not isinstance(stored, dict):
        return {}
    kept: dict[str, list[str]] = {}
    for name, ids in stored.items():
        if not isinstance(name, str) or not SERVICE_ID.match(name):
            continue
        if not isinstance(ids, list):
            continue
        kept[name] = [
            item for item in ids if isinstance(item, str) and MODEL_ID.match(item)
        ]
    return kept


def _read_hidden_starters(conn) -> list[str]:
    """The names of the shipped starters the operator hid.

    A damaged value hides nothing: every starter shows again.
    """

    stored = _stored_json(conn, HIDDEN_STARTERS_KEY)
    if not isinstance(stored, list):
        return []
    names = [item for item in stored if isinstance(item, str)]
    try:
        return Preferences(hidden_starters=names).hidden_starters
    except ValidationError:
        return []


def _read_agent(conn, custom: CustomChatPreferences) -> AgentPreferences:
    """The saved agent choice, or Grok. A damaged part falls back alone."""

    stored = _stored_json(conn, AGENT_KEY)
    if not isinstance(stored, dict):
        return AgentPreferences()
    values = _valid_stored_fields(AgentPreferences, stored)
    provider = str(values.get("provider") or AgentPreferences().provider)
    values["model"] = _model_of(
        provider, str(values.get("model") or ""), _service_of(custom)
    )
    return AgentPreferences(**values)


def _agent_written(
    wanted: AgentPreferences, custom: CustomChat | None = None
) -> AgentPreferences:
    """The agent choice to write, with a model of its provider."""

    model = _model_of(wanted.provider, wanted.model, custom)
    if model == wanted.model:
        return wanted
    return wanted.model_copy(update={"model": model})


def read_preferences(conn) -> Preferences:
    """Everything the Mac holds for the operator."""

    custom = _read_custom_chat(conn)
    return Preferences(
        create_sections_open=_read_sections(conn),
        advisor=_read_advisor(conn, custom),
        describe=_read_describe(conn, custom),
        custom_chat=custom,
        defaults=_read_defaults(conn),
        video_defaults=_read_video_defaults(conn),
        run_on_by_screen=_read_run_on_by_screen(conn),
        gallery=_read_gallery(conn),
        expressions=_read_expressions(conn),
        word_poses=_read_word_poses(conn),
        spend=_read_spend(conn),
        express_setup=_read_express_setup(conn),
        tutorial=_read_tutorial(conn),
        service_models=_read_service_models(conn),
        hidden_starters=_read_hidden_starters(conn),
        agent=_read_agent(conn, custom),
        prompt_overrides=read_prompt_overrides(conn),
        time_zone=_read_time_zone(conn),
        private_carries_to_edits=_read_private_carries_to_edits(conn),
    )


def _store(conn, key: str, value: str) -> None:
    """One preference, written under its own key."""

    conn.execute(
        "INSERT INTO preferences (key, value_json, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, "
        "updated_at = excluded.updated_at",
        (key, value, utc_now().isoformat()),
    )


def _save(conn, preferences: Preferences) -> None:
    """The parts, written under their own keys."""

    with transaction(conn):
        _store(conn, SECTIONS_KEY, preferences.create_sections_open.model_dump_json())
        _store(conn, ADVISOR_KEY, preferences.advisor.model_dump_json())
        _store(conn, DESCRIBE_KEY, preferences.describe.model_dump_json())
        _store(conn, CUSTOM_CHAT_KEY, preferences.custom_chat.model_dump_json())
        _store(conn, DEFAULTS_KEY, preferences.defaults.model_dump_json())
        _store(
            conn,
            VIDEO_DEFAULTS_KEY,
            preferences.video_defaults.model_dump_json(),
        )
        _store(
            conn,
            RUN_ON_BY_SCREEN_KEY,
            preferences.run_on_by_screen.model_dump_json(),
        )
        _store(conn, GALLERY_KEY, preferences.gallery.model_dump_json())
        _store(conn, EXPRESSIONS_KEY, preferences.expressions.model_dump_json())
        _store(conn, WORD_POSES_KEY, preferences.word_poses.model_dump_json())
        _store(conn, SPEND_KEY, _spend_json(preferences.spend))
        _store(
            conn,
            EXPRESS_SETUP_KEY,
            preferences.express_setup.model_dump_json(),
        )
        _store(
            conn,
            TUTORIAL_KEY,
            preferences.tutorial.model_dump_json(),
        )
        _store(
            conn,
            SERVICE_MODELS_KEY,
            json.dumps(preferences.service_models),
        )
        _store(conn, HIDDEN_STARTERS_KEY, json.dumps(preferences.hidden_starters))
        _store(conn, AGENT_KEY, preferences.agent.model_dump_json())
        _store(conn, TIME_ZONE_KEY, json.dumps(preferences.time_zone))
        _store(
            conn,
            PRIVATE_CARRIES_TO_EDITS_KEY,
            json.dumps(preferences.private_carries_to_edits),
        )
        # A thing that is not in the library any more has no picture: the
        # picture of a deleted pose in words or expression goes away with
        # it. A thing that keeps its id keeps its picture.
        prune_cover_links(
            conn,
            COVER_KIND_EXPRESSION,
            [item.id for item in preferences.expressions.items],
        )
        prune_cover_links(
            conn,
            COVER_KIND_WORD_POSE,
            [item.id for item in preferences.word_poses.items],
        )


def _spend_json(spend: SpendPreferences) -> str:
    """The spend limit as it is kept: the caps and nothing else.

    The old limit in dollars is never kept: it is an input alias, and
    the caps are the one authority. Only the fields that are stored are
    written down.
    """

    return json.dumps(
        {
            name: getattr(spend, name)
            for name in SpendPreferences.model_fields
            if name != "max_video_usd"
        }
    )


def save_spend(conn, spend: SpendPreferences) -> None:
    """The spend limit, written under its own key.

    The limit is one part of the operator's own settings: it is written
    here, and read back by ``read_preferences``.
    """

    with transaction(conn):
        _store(conn, SPEND_KEY, _spend_json(spend))


def _merge(
    base: BaseModel, patch: BaseModel, *, clearable: set[str] | None = None
) -> dict[str, Any]:
    """The fields of ``base``, with the named fields of ``patch`` over them.

    A field the patch names is taken from the patch. Null keeps the value
    already held unless the field explicitly has a clearable empty state.
    """

    merged: dict[str, Any] = {}
    named = getattr(patch, "model_fields_set", set())
    clearable = clearable or set()
    for name in type(base).model_fields:
        if name in named and (getattr(patch, name) is not None or name in clearable):
            merged[name] = getattr(patch, name)
        else:
            merged[name] = getattr(base, name)
    return merged


def merge_spend(current: SpendPreferences, patch: SpendUpdate) -> SpendPreferences:
    """Apply either spend endpoint's patch with the same legacy alias rule."""

    changes = patch.model_dump(exclude_none=True)
    alias = changes.pop("max_video_usd", None)
    if alias is not None:
        per_job = dict(current.provider_job_cap_ticks)
        per_job[DEFAULT_PROVIDER_ID] = usd_to_ticks(alias)
        changes["provider_job_cap_ticks"] = per_job
    kept = {name: getattr(current, name) for name in SpendPreferences.model_fields}
    return SpendPreferences.model_validate({**kept, **changes})


def _advisor_written(
    current: AdvisorPreferences,
    wanted: AdvisorPreferences,
    custom: CustomChat | None = None,
) -> AdvisorPreferences:
    """The Advisor settings to write, whole."""

    del current
    model = _model_of(wanted.provider, wanted.model, custom)
    if model == wanted.model:
        return wanted
    return wanted.model_copy(update={"model": model})


def _describe_written(
    wanted: DescribePreferences, custom: CustomChat | None = None
) -> DescribePreferences:
    """The Describe choice to write, with a model of its provider."""

    model = _model_of(wanted.provider, wanted.model, custom)
    if model == wanted.model:
        return wanted
    return wanted.model_copy(update={"model": model})


def _service_models_written(
    wanted: dict[str, list[str]],
    definitions: Sequence[ProviderDefinition],
) -> dict[str, list[str]]:
    """The models of the services that may be saved.

    A service that this Mac does not know is refused. A model that the
    service does not have is dropped: it may have been taken away from
    the manifest since the operator last saw it, and this Mac cannot
    make it any more.
    """

    known_services = provider_models.known_service_ids(definitions)
    kept: dict[str, list[str]] = {}
    for service_id, ids in wanted.items():
        if service_id not in known_services:
            raise StudioMacError(
                "invalid_request",
                "That service is not known on this Mac.",
                status=422,
                field="service_models",
            )
        known = provider_models.known_model_ids(service_id, definitions)
        kept[service_id] = [item for item in ids if item in known]
    return kept


def _service_models_merged(
    current: dict[str, list[str]],
    wanted: dict[str, list[str]],
) -> dict[str, list[str]]:
    """The choice of the operator, with the services that were named.

    A service that is named is replaced as a whole: the list is the
    models of it that are shown. A service that is not named keeps the
    models it had.
    """

    merged = dict(current)
    merged.update(wanted)
    return merged


@router.get("/api/preferences", response_model=Preferences)
async def get_preferences(request: Request) -> Preferences:
    return read_preferences(request.app.state.db)


@router.put("/api/preferences", response_model=Preferences)
async def put_preferences(payload: PreferencesUpdate, request: Request) -> Preferences:
    """Replace the preferences.

    A part that is not in the request keeps the value the Mac already
    holds, so that one screen may save its own part alone.

    The parts that are no longer choices of the operator - the Quick
    Create sections, the page size of the gallery and the method of the
    pose maker - are accepted and ignored: an older client keeps working.
    """

    conn = request.app.state.db
    current = read_preferences(conn)
    custom = _custom_service(conn)
    defaults = payload.defaults if payload.defaults is not None else current.defaults
    custom_chat = current.custom_chat
    if payload.custom_chat is not None:
        custom_address = _clean_address(payload.custom_chat.base_url)
        custom_chat = payload.custom_chat.model_copy(
            update={
                "base_url": custom_address,
                # Cached models belong only to the address that published
                # them. A changed address waits for Load models.
                "models_cached": (
                    current.custom_chat.models_cached
                    if custom_address == current.custom_chat.base_url
                    else []
                ),
            }
        )
    if payload.defaults is not None:
        # The defaults are written whole: what is written is checked.
        _check_pose_maker(defaults, request.app.state.registry)
        # A pose picture is the mannequin: the old stick figure is not
        # refused, it is ignored.
        defaults = defaults.model_copy(
            update={"pose_maker_method": POSE_MAKER_METHOD})
    preferences = Preferences(
        create_sections_open=current.create_sections_open,
        advisor=(
            _advisor_written(current.advisor, payload.advisor, custom)
            if payload.advisor is not None
            else current.advisor
        ),
        describe=(
            _describe_written(payload.describe, custom)
            if payload.describe is not None
            else current.describe
        ),
        custom_chat=custom_chat,
        defaults=defaults,
        video_defaults=(
            payload.video_defaults
            if payload.video_defaults is not None
            else current.video_defaults
        ),
        run_on_by_screen=(
            payload.run_on_by_screen
            if payload.run_on_by_screen is not None
            else current.run_on_by_screen
        ),
        gallery=current.gallery,
        expressions=(
            payload.expressions
            if payload.expressions is not None
            else current.expressions
        ),
        word_poses=(
            payload.word_poses
            if payload.word_poses is not None
            else current.word_poses
        ),
        spend=payload.spend if payload.spend is not None else current.spend,
        express_setup=(
            payload.express_setup
            if payload.express_setup is not None
            else current.express_setup
        ),
        tutorial=(
            payload.tutorial
            if payload.tutorial is not None
            else current.tutorial
        ),
        service_models=(
            _service_models_written(
                payload.service_models, request.app.state.provider_definitions
            )
            if payload.service_models is not None
            else current.service_models
        ),
        hidden_starters=(
            payload.hidden_starters
            if payload.hidden_starters is not None
            else current.hidden_starters
        ),
        agent=(
            _agent_written(payload.agent, custom)
            if payload.agent is not None
            else current.agent
        ),
        prompt_overrides=current.prompt_overrides,
        time_zone=(
            payload.time_zone if payload.time_zone is not None else current.time_zone
        ),
        private_carries_to_edits=(
            payload.private_carries_to_edits
            if payload.private_carries_to_edits is not None
            else current.private_carries_to_edits
        ),
    )
    _save(conn, preferences)
    return preferences


@router.patch("/api/preferences", response_model=Preferences)
async def patch_preferences(payload: PreferencesPatch, request: Request) -> Preferences:
    """Patch preferences and turn merged settings validation into a 422."""

    try:
        return _patch_preferences(payload, request)
    except ValidationError as exc:
        raise StudioMacError(
            "invalid_request", "That setting is not valid.", status=422
        ) from exc


def _patch_preferences(payload: PreferencesPatch, request: Request) -> Preferences:
    """Change the fields that are named, and only those.

    Every other field keeps the value the Mac already holds: one switch
    may be turned without the rest of the settings moving.

    The parts that are no longer choices of the operator - the Quick
    Create sections, the page size of the gallery and the method of the
    pose maker - are accepted and ignored: an older client keeps working.
    """

    conn = request.app.state.db
    current = read_preferences(conn)
    custom = _custom_service(conn)
    sections = current.create_sections_open
    advisor = current.advisor
    describe = current.describe
    custom_chat = current.custom_chat
    defaults = current.defaults
    video_defaults = current.video_defaults
    run_on_by_screen = current.run_on_by_screen
    gallery = current.gallery
    expressions = current.expressions
    word_poses = current.word_poses
    spend = current.spend
    express_setup = current.express_setup
    tutorial = current.tutorial
    service_models = current.service_models
    if payload.advisor is not None:
        merged = _merge(current.advisor, payload.advisor)
        # A null instruction text means "no change": there is nothing to
        # clear it to. An empty text puts the shipped text back.
        for name in (
            "rules",
            "family_rules",
            "picture_rules",
            "advanced_rules",
            "extra_guidance",
        ):
            if merged.get(name) is None:
                merged[name] = getattr(current.advisor, name)
        merged["model"] = _model_of(
            merged.get("provider"), str(merged.get("model") or ""), custom
        )
        advisor = AdvisorPreferences(**merged)
    agent = current.agent
    if payload.agent is not None:
        merged = _merge(current.agent, payload.agent)
        merged["model"] = _model_of(
            merged.get("provider"), str(merged.get("model") or ""), custom
        )
        agent = AgentPreferences(**merged)
    if payload.describe is not None:
        merged = _merge(current.describe, payload.describe)
        merged["model"] = _model_of(
            merged.get("provider"), str(merged.get("model") or ""), custom
        )
        describe = DescribePreferences(**merged)
    if payload.custom_chat is not None:
        merged = _merge(current.custom_chat, payload.custom_chat)
        if merged.get("base_url") is None:
            merged["base_url"] = current.custom_chat.base_url
        custom_address = _clean_address(str(merged.get("base_url") or ""))
        merged["base_url"] = custom_address
        # The models of the service are read from the service itself, and
        # they are never written by hand. A cached list belongs only to the
        # address that published it.
        merged["models_cached"] = (
            current.custom_chat.models_cached
            if custom_address == current.custom_chat.base_url
            else []
        )
        custom_chat = CustomChatPreferences(**merged)
    if payload.defaults is not None:
        merged = _merge(
            current.defaults,
            payload.defaults,
            clearable={
                "connector",
                "engine",
                "custom_width",
                "custom_height",
                "pose_maker_engine",
            },
        )
        # A null value means "no change": a number of pictures, a number of
        # megapixels and a switch have no empty state to be cleared to. The
        # words of the pose maker are the same: an empty text puts the
        # shipped text back.
        for name in (
            "max_edit_pictures",
            "shrink_pose_pictures",
            "pose_megapixels",
            "pose_maker_method",
            "pose_maker_prompt",
        ):
            if merged.get(name) is None:
                merged[name] = getattr(current.defaults, name)
        # A pose picture is the mannequin: the old stick figure is not
        # refused, it is ignored.
        if "pose_maker_method" in payload.defaults.model_fields_set:
            merged["pose_maker_method"] = POSE_MAKER_METHOD
        defaults = DefaultsPreferences(**merged)
        # Only what the request names is checked: a setting that was
        # stored before and is not named here is not written now, and it
        # may not stop the rest of the settings from being saved.
        if "pose_maker_engine" in payload.defaults.model_fields_set:
            _check_pose_engine(defaults.pose_maker_engine, request.app.state.registry)
    if payload.video_defaults is not None:
        merged = _merge(
            current.video_defaults,
            payload.video_defaults,
            clearable={"connector", "engine", "duration", "resolution", "quality"},
        )
        # A null value means "no change": the mode and the sound have no
        # empty state to be cleared to. The service, the engine, the
        # length, the resolution and the model are cleared by a null.
        for name in ("mode", "sound"):
            if merged.get(name) is None:
                merged[name] = getattr(current.video_defaults, name)
        video_defaults = VideoDefaultsPreferences(**merged)
    if payload.run_on_by_screen is not None:
        # The Run on of each screen is changed key by key: a screen that is
        # not named keeps the service it had, and a null service clears
        # that screen's choice.
        merged = _merge(
            current.run_on_by_screen,
            payload.run_on_by_screen,
            clearable={"photo_edits", "edit_video"},
        )
        run_on_by_screen = RunOnByScreenPreferences(**merged)
    if payload.expressions is not None:
        # The library is replaced as a whole: the list the operator sends
        # is the list the Mac keeps.
        expressions = payload.expressions
    if payload.word_poses is not None:
        # The word poses are replaced as a whole, like the expressions.
        word_poses = payload.word_poses
    if payload.spend is not None:
        # The old limit in dollars is an input alias: the model turns it
        # into the cap of one job of the service and drops it.
        spend = merge_spend(current.spend, payload.spend)
    if payload.express_setup is not None:
        merged = _merge(current.express_setup, payload.express_setup)
        # A null value means "no change": a switch and a step have no
        # empty state to be cleared to.
        for name in ("done", "current_step"):
            if merged.get(name) is None:
                merged[name] = getattr(current.express_setup, name)
        express_setup = ExpressSetupPreferences(**merged)
    if payload.tutorial is not None:
        merged = _merge(
            current.tutorial, payload.tutorial, clearable={"since"}
        )
        # A null value means "no change": a switch, a step, the steps that
        # were skipped and the counts of the libraries have no empty state
        # to be cleared to. The moment the step on now began is the one
        # exception: a null there puts the tutorial back to the start.
        for name in ("done", "current_step", "skipped", "baseline"):
            if merged.get(name) is None:
                merged[name] = getattr(current.tutorial, name)
        tutorial = TutorialPreferences(**merged)
    if payload.service_models is not None:
        # A service that is named is replaced as a whole: the list is
        # the models of it that are shown. A service that is not named
        # keeps the models it had.
        merged = _service_models_merged(current.service_models, payload.service_models)
        service_models = _service_models_written(
            merged, request.app.state.provider_definitions
        )
    preferences = Preferences(
        create_sections_open=sections,
        advisor=advisor,
        describe=describe,
        custom_chat=custom_chat,
        defaults=defaults,
        video_defaults=video_defaults,
        run_on_by_screen=run_on_by_screen,
        gallery=gallery,
        expressions=expressions,
        word_poses=word_poses,
        spend=spend,
        express_setup=express_setup,
        tutorial=tutorial,
        service_models=service_models,
        hidden_starters=(
            payload.hidden_starters
            if payload.hidden_starters is not None
            else current.hidden_starters
        ),
        agent=agent,
        prompt_overrides=current.prompt_overrides,
        time_zone=(
            payload.time_zone if payload.time_zone is not None else current.time_zone
        ),
        private_carries_to_edits=(
            payload.private_carries_to_edits
            if payload.private_carries_to_edits is not None
            else current.private_carries_to_edits
        ),
    )
    _save(conn, preferences)
    return preferences
