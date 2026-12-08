"""A selected output stays selected across Gallery, editors and Advisor."""

from pathlib import Path

from studio_mac import advisor
from studio_mac.models import AdviseDetails, AdviseReference


WEB = Path(__file__).resolve().parents[2] / "studio_mac" / "web"


def words(name: str) -> str:
    return (WEB / name).read_text()


def test_gallery_handoffs_and_picker_carry_the_artifact() -> None:
    gallery = words("gallery.js")
    picker = words("components.js")
    assert "intent: 'gallery-source', jobId: job.job_id," in gallery
    assert "intent: 'animate-source', jobId: job.job_id," in gallery
    assert gallery.count("artifactId: artifact.artifact_id") >= 3
    assert "picked_artifact_id: artifact.artifact_id" in picker
    assert "artifacts: [artifact]" in picker


def test_create_and_animate_submit_and_preview_the_selected_artifact() -> None:
    create = words("create.js")
    animate = words("animate.js")
    assert "artifact_id: model.source.artifactId || null" in create
    assert "inputs: inputsFor()" in create
    assert "item.artifact_id === model.source.artifactId" in create
    assert "item.artifact_id === handoff.artifactId" in animate
    assert "artifact_id: job.artifact_id" in animate


def test_advisor_contract_accepts_the_selector_and_real_clip_task() -> None:
    reference = AdviseReference(n=1, role="first", job_id="job", artifact_id="artifact")
    details = AdviseDetails(mode_id="first_last", duration=6, references=[reference])
    assert details.references[0].artifact_id == "artifact"
    text = advisor.build_system_prompt(
        mode="video", style="light", max_words=80, extra_guidance="",
        details=details.model_dump(),
    )
    assert advisor.VIDEO_TASK_RULES["first_last"] in text
    assert "6 seconds" in text


def test_unknown_picture_engine_is_neutral_and_known_one_is_named() -> None:
    unknown = advisor.build_system_prompt(
        mode="picture", style="light", max_words=80, extra_guidance="",
        details={"engine_id": "future-engine"},
    )
    known = advisor.build_system_prompt(
        mode="picture", style="light", max_words=80, extra_guidance="",
        details={"engine_id": "turbo"},
    )
    assert advisor.UNKNOWN_MODEL_RULES in unknown
    assert advisor.MODEL_RULES not in unknown
    assert "Qwen-Image 2.1" in known


def test_gallery_supersedes_stale_queries_and_walks_visible_entries() -> None:
    gallery = words("gallery.js")
    assert "const request = ++model.requestCounter" in gallery
    assert "query !== picturesQuery(wanted)" in gallery
    assert "request !== model.requestCounter || query !== picturesQuery(page)" in gallery
    assert "const items = visible().filter((item) => artifactOf(item));" in gallery
