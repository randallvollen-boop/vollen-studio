"""The advice a machine gets, and the guide that says it in words.

The table is the memory tiers of the plan
(``docs/plans/2026-11-22-studio-mac-larger-macs.md``) and the families
of ``studio_mac/families.py``. Every row of the guide is here, and so
are the edges: a card whose size is not known, and a machine nothing is
known about.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from studio_mac import machine_advice
from studio_mac.families import KLEIN_FILES, KREA_FILES
from studio_mac.model_profiles import TEXT_ENCODER, VAE

#: The checkout this test reads.
PROJECT_DIR = Path(__file__).resolve().parents[2]

#: The guide that says all of this in words.
GUIDE = PROJECT_DIR / "docs" / "guide" / "choose-your-model.md"

#: The script the installers call.
SCRIPT = PROJECT_DIR / "scripts" / "recommend_model.py"


# --------------------------------------------------------------------------
# the table
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("memory_gb", "family", "variant", "max_pictures", "shrink_pose"),
    [
        (16, "flux2-klein", "small", 2, True),
        (32, "qwen21", "small", 3, True),
        (64, "qwen21", "medium", 6, True),
        (128, "qwen21", "medium", 10, False),
        (256, "qwen21", "full", 16, False),
        (512, "qwen21", "full", 16, False),
    ],
)
def test_an_apple_silicon_gets_the_tier_of_its_memory(
    memory_gb: int,
    family: str,
    variant: str,
    max_pictures: int,
    shrink_pose: bool,
) -> None:
    answer = machine_advice.recommend(memory_gb, "apple", None, True)

    assert answer["family"] == family
    assert answer["variant"] == variant
    assert answer["max_pictures"] == max_pictures
    assert answer["shrink_pose"] is shrink_pose


@pytest.mark.parametrize(
    ("vram_gb", "family", "variant", "max_pictures", "shrink_pose"),
    [
        (8, "flux2-klein", "small", 2, True),
        (12, "qwen21", "small", 3, True),
        (16, "qwen21", "medium", 6, True),
        (24, "qwen21", "fp8", 10, False),
        (32, "qwen21", "full", 16, False),
        (48, "qwen21", "full", 16, False),
    ],
)
def test_a_card_of_its_own_gets_the_tier_of_its_size(
    vram_gb: int,
    family: str,
    variant: str,
    max_pictures: int,
    shrink_pose: bool,
) -> None:
    answer = machine_advice.recommend(None, "nvidia", vram_gb, False)

    assert answer["family"] == family
    assert answer["variant"] == variant
    assert answer["max_pictures"] == max_pictures
    assert answer["shrink_pose"] is shrink_pose


@pytest.mark.parametrize(
    ("memory_gb", "family", "variant", "max_pictures"),
    [
        (32, "qwen21", "small", 3),
        (128, "qwen21", "medium", 10),
    ],
)
def test_a_pc_with_unified_memory_gets_the_tier_of_its_memory(
    memory_gb: int, family: str, variant: str, max_pictures: int
) -> None:
    answer = machine_advice.recommend(memory_gb, "other", None, True)

    assert answer["family"] == family
    assert answer["variant"] == variant
    assert answer["max_pictures"] == max_pictures


def test_a_16_gigabyte_mac_gets_the_klein_pair_and_is_marked_as_untested() -> None:
    answer = machine_advice.recommend(16, "apple", None, True)

    assert answer["family"] == "flux2-klein"
    assert answer["variant"] == "small"
    assert answer["max_pictures"] == 2
    assert any("not yet tested" in note.lower() for note in answer["notes"])


def test_an_apple_gpu_is_never_told_to_use_fp8() -> None:
    answer = machine_advice.recommend(32, "apple", None, True)

    assert answer["variant"] != "fp8"
    assert any("no fp8" in note for note in answer["notes"])


def test_an_nvidia_card_may_be_told_to_use_fp8() -> None:
    answer = machine_advice.recommend(None, "nvidia", 24, False)

    assert answer["variant"] == "fp8"
    assert any("fp8" in note for note in answer["notes"])
    assert any("not yet tested" in note.lower() for note in answer["notes"])


# --------------------------------------------------------------------------
# the edges
# --------------------------------------------------------------------------


def test_a_card_of_an_unknown_size_follows_the_memory_alone() -> None:
    answer = machine_advice.recommend(64, "nvidia", None, False)

    assert answer["family"] == "qwen21"
    assert answer["variant"] == "medium"
    assert any("VRAM" in note for note in answer["notes"])


def test_a_machine_nothing_is_known_about_gets_the_safe_answer() -> None:
    answer = machine_advice.recommend(None, "other", None, False)

    assert answer["family"] == "flux2-klein"
    assert answer["variant"] == "small"
    assert answer["max_pictures"] == 2
    assert answer["shrink_pose"] is True


def test_a_memory_that_cannot_be_read_is_not_a_number() -> None:
    answer = machine_advice.recommend("lots", "apple", None, True)

    assert answer["family"] == "flux2-klein"
    assert answer["max_pictures"] == 2


def test_a_gpu_that_is_not_known_is_treated_as_another_one() -> None:
    answer = machine_advice.recommend(32, "something else", None, False)

    assert answer["family"] == "qwen21"
    assert answer["variant"] == "small"


def test_the_answer_always_has_the_same_keys() -> None:
    answer = machine_advice.recommend(32, "apple", None, True)

    assert set(answer) == {
        "family", "variant", "max_pictures", "shrink_pose", "notes",
    }
    assert isinstance(answer["notes"], list)
    assert all(isinstance(note, str) for note in answer["notes"])


def test_the_answer_is_the_same_every_time() -> None:
    first = machine_advice.recommend(64, "apple", None, True)
    second = machine_advice.recommend(64, "apple", None, True)

    assert first == second


def test_the_answer_does_not_change_the_facts_it_was_given() -> None:
    machine_advice.recommend(64, "apple", None, True)

    assert machine_advice.advice_of(64, "apple", None, True) == (
        machine_advice.advice_of(64, "apple", None, True)
    )


def test_every_family_of_the_table_is_one_of_the_families_of_the_studio() -> None:
    from studio_mac.families import family_by_id

    for memory in (16, 32, 64, 128, 256, 512):
        answer = machine_advice.recommend(memory, "apple", None, True)
        assert answer["family"] in family_by_id


def test_the_download_of_a_variant_is_the_room_it_takes() -> None:
    advice = machine_advice.advice_of(32, "apple", None, True)

    assert advice.download_gb == 11.4
    assert advice.family_label == "Qwen-Image 2.1 Turbo"
    assert advice.variant_label == "Small (Q4 GGUF)"


def test_the_one_line_says_what_the_machine_may_run() -> None:
    advice = machine_advice.advice_of(32, "apple", None, True)

    line = machine_advice.summary_line(advice)

    assert "Qwen-Image 2.1 Turbo" in line
    assert "3 pictures per edit" in line
    assert "0.25 MP" in line


# --------------------------------------------------------------------------
# the size of every family
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("memory_gb", "qwen", "klein", "krea"),
    [
        (16, "", "small", ""),
        (32, "small", "small", "small"),
        (64, "medium", "medium", "medium"),
        (128, "medium", "full", "full"),
        (256, "full", "full", "full"),
        (512, "full", "full", "full"),
    ],
)
def test_every_family_gets_the_size_of_the_memory(
    memory_gb: int, qwen: str, klein: str, krea: str
) -> None:
    answer = machine_advice.family_sizes(memory_gb)

    assert answer["qwen21"] == qwen
    assert answer["flux2-klein"] == klein
    assert answer["krea2"] == krea


def test_a_machine_that_cannot_be_read_gets_the_safe_size() -> None:
    answer = machine_advice.family_sizes(None)

    assert answer["flux2-klein"] == "small"
    assert answer["qwen21"] == ""
    assert answer["krea2"] == ""


def test_a_memory_that_cannot_be_read_is_not_a_size() -> None:
    assert machine_advice.family_sizes("lots")["qwen21"] == ""


def test_the_answer_of_every_family_is_the_same_every_time() -> None:
    first = machine_advice.family_sizes(128)
    second = machine_advice.family_sizes(128)

    assert first == second


def test_every_size_has_a_name_and_a_room() -> None:
    for size in ("small", "medium", "full"):
        assert machine_advice.size_label(size)
    assert machine_advice.size_room_gb("qwen21", "medium") == 15.5
    assert machine_advice.size_room_gb("qwen21", "nothing") == 0.0


def test_the_size_of_a_family_agrees_with_the_family_it_names() -> None:
    """The advice of a machine names a size that machine may run."""

    for memory in (16, 32, 64, 128, 256, 512):
        advice = machine_advice.advice_of(memory, "apple", None, True)
        sizes = machine_advice.family_sizes(memory)
        assert sizes[advice.family] == advice.variant


# --------------------------------------------------------------------------
# the guide
# --------------------------------------------------------------------------


def test_the_guide_is_there() -> None:
    assert GUIDE.is_file()


def test_the_guide_names_every_file_of_the_public_build() -> None:
    text = GUIDE.read_text(encoding="utf-8")

    for file in (TEXT_ENCODER, VAE, *KLEIN_FILES, *KREA_FILES):
        assert file.name in text, file.name


def test_the_guide_carries_the_hash_of_every_pinned_file() -> None:
    text = GUIDE.read_text(encoding="utf-8")

    for file in (TEXT_ENCODER, *KLEIN_FILES, *KREA_FILES):
        assert file.sha256 in text, file.name


def test_the_guide_names_the_turbo_of_the_default_profile() -> None:
    from studio_mac.model_profiles import PROFILES

    text = GUIDE.read_text(encoding="utf-8")

    assert PROFILES["qwen-turbo-8"].unet.name in text
    assert "qwen-turbo-8" in text




def test_the_guide_says_where_the_files_go() -> None:
    text = GUIDE.read_text(encoding="utf-8")

    assert "models/diffusion_models" in text
    assert "models/text_encoders" in text
    assert "models/vae" in text
    assert "ComfyUI-GGUF" in text
    assert "shasum -a 256" in text
    assert "Get-FileHash" in text


def test_the_guide_says_how_to_read_the_machine() -> None:
    text = GUIDE.read_text(encoding="utf-8")

    assert "About This Mac" in text
    assert "Task Manager" in text
    assert "nvidia-smi" in text
    assert "/system_stats" in text


# --------------------------------------------------------------------------
# the script
# --------------------------------------------------------------------------


def run_script(*arguments: str) -> subprocess.CompletedProcess:
    """Run the script and give back what it said."""

    return subprocess.run(
        [sys.executable, str(SCRIPT), *arguments],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=str(PROJECT_DIR),
    )


def test_the_script_prints_the_recommendation_and_the_guide() -> None:
    result = run_script("--memory-gb", "32", "--gpu", "apple")

    assert result.returncode == 0, result.stderr
    assert "Qwen-Image 2.1 Turbo" in result.stdout
    assert "choose-your-model" in result.stdout


def test_the_script_may_be_asked_for_json() -> None:
    result = run_script("--memory-gb", "64", "--gpu", "apple", "--json")

    assert result.returncode == 0, result.stderr
    body = json.loads(result.stdout)
    assert body["recommendation"]["family"] == "qwen21"
    assert body["recommendation"]["variant"] == "medium"
    assert body["recommendation"]["max_pictures"] == 6
    assert body["machine"]["memory_gb"] == 64
    assert body["guide"]["page"] == "choose-your-model"


def test_the_script_does_not_read_the_machine_when_it_is_told() -> None:
    """A machine that is given is a machine that is not looked for."""

    result = run_script("--memory-gb", "8", "--gpu", "nvidia", "--vram-gb", "8",
                         "--json")

    assert result.returncode == 0, result.stderr
    body = json.loads(result.stdout)
    assert body["machine"]["source"] == "the command line"
    assert body["recommendation"]["family"] == "flux2-klein"


def test_the_script_is_stdlib_only() -> None:
    """The script may run before anything is installed."""

    text = SCRIPT.read_text(encoding="utf-8")

    for forbidden in ("import requests", "import httpx", "import pydantic",
                      "import numpy", "import torch"):
        assert forbidden not in text, forbidden
