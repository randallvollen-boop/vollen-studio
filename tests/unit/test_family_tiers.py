"""The sizes of the model families, and what the studio says of them.

A size is a set of files: Small, Medium or Full. Only the sizes whose
files are known in this repo are written down, and the size a machine
should use is the advice of ``machine_advice.py``. The two are never
the same thing: a size that is recommended is not a size that is
installed.
"""

from __future__ import annotations

from pathlib import Path

from studio_mac import families as registry
from studio_mac.config import Settings
from studio_mac.families import (
    KLEIN_FILES,
    KLEIN_TIERS,
    KREA_FILES,
    KREA_TIERS,
    comfy_folder,
    families,
    qwen_tiers,
    tier_folders,
)
from studio_mac.machine_advice import FULL, MEDIUM, SMALL
from studio_mac.model_profiles import PROFILES, profile_files

#: The sizes, from the smallest to the largest.
ORDER = {SMALL: 1, MEDIUM: 2, FULL: 3}


def _settings(tmp_path: Path, profile_id: str = "") -> Settings:
    """The settings of a Mac that runs one model profile."""

    env = {
        "STUDIO_MAC_DATA_ROOT": str(tmp_path / "studio-mac"),
        "STUDIO_MAC_PORT": "8190",
    }
    if profile_id:
        env["STUDIO_MAC_MODEL_PROFILE"] = profile_id
    return Settings.from_env(env)


def _room_of(files) -> float:
    """How much room a set of files takes, as the guide counts it."""

    total = sum(file.size_bytes or 0 for file in files)
    return round(total / 1_000_000_000, 1)


# --------------------------------------------------------------------------
# the tables
# --------------------------------------------------------------------------


def test_every_family_knows_at_least_one_size() -> None:
    for spec in registry.FAMILIES:
        assert spec.tiers, spec.id


def test_the_sizes_of_a_family_go_from_the_smallest_to_the_largest() -> None:
    for spec in registry.FAMILIES:
        ranks = [ORDER[tier.id] for tier in spec.tiers]
        assert ranks == sorted(ranks), spec.id


def test_every_size_says_what_it_costs_and_what_it_needs() -> None:
    for spec in registry.FAMILIES:
        for tier in spec.tiers:
            assert tier.size, tier.id
            assert tier.label, tier.id
            assert tier.files, tier.id
            assert tier.approx_gb > 0, tier.id
            assert tier.min_memory_gb > 0, tier.id


def test_the_small_size_of_a_family_is_the_files_of_the_family() -> None:
    for spec in registry.FAMILIES:
        small = next(tier for tier in spec.tiers if tier.id == SMALL)
        assert [file.name for file in small.files] == [
            file.name for file in spec.files
        ], spec.id


def test_the_small_size_never_names_a_file_that_is_not_pinned() -> None:
    """A size the registry knows is a size with a hash and a size."""

    for spec in registry.FAMILIES:
        pinned = {file.name for file in spec.files}
        small = next(tier for tier in spec.tiers if tier.id == SMALL)
        for file in small.files:
            assert file.name in pinned, file.name
            assert file.sha256, file.name
            assert file.size_bytes, file.name


def test_the_room_of_a_size_is_the_room_of_its_files() -> None:
    for spec in registry.FAMILIES:
        small = next(tier for tier in spec.tiers if tier.id == SMALL)
        assert small.approx_gb == _room_of(small.files), spec.id


def test_the_klein_family_knows_the_pinned_pair_and_the_q8_model() -> None:
    small = next(tier for tier in KLEIN_TIERS if tier.id == SMALL)
    medium = next(tier for tier in KLEIN_TIERS if tier.id == MEDIUM)

    assert [file.name for file in small.files] == [
        file.name for file in KLEIN_FILES
    ]
    assert "flux-2-klein-4b-Q8_K_M.gguf" in [file.name for file in medium.files]
    # The model file of the bigger size is not pinned in this repo.
    assert medium.files[0].sha256 == ""
    assert medium.files[0].size_bytes is None


def test_the_krea_family_carries_the_small_size_alone() -> None:
    """The name of the bigger files of this model is not known here."""

    assert [tier.id for tier in KREA_TIERS] == [SMALL]
    assert [file.name for file in KREA_TIERS[0].files] == [
        file.name for file in KREA_FILES
    ]


def test_the_bigger_sizes_of_the_qwen_family_belong_to_the_turbo_model() -> None:
    tiers = qwen_tiers(PROFILES["qwen-turbo-8"])
    medium = next(tier for tier in tiers if tier.id == MEDIUM)
    full = next(tier for tier in tiers if tier.id == FULL)

    assert "qwen-image-2.1-turbo-Q8_K_M.gguf" in [
        file.name for file in medium.files
    ]
    assert "qwen-image-2.1-turbo-bf16.safetensors" in [
        file.name for file in full.files
    ]
    # The encoder and the VAE are the ones of the small size.
    assert [file.name for file in medium.files[1:]] == [
        file.name for file in full.files[1:]
    ]


def test_a_profile_without_known_names_carries_the_small_size_alone() -> None:
    for profile in PROFILES.values():
        tiers = qwen_tiers(profile)
        if profile.id == "qwen-turbo-8":
            assert [tier.id for tier in tiers] == [SMALL, MEDIUM, FULL]
        else:
            assert [tier.id for tier in tiers] == [SMALL]




def test_the_families_that_do_not_follow_a_profile_keep_their_sizes(
    tmp_path: Path,
) -> None:
    for spec in families(_settings(tmp_path)):
        if spec.follows_profile:
            continue
        assert spec.tiers


def test_the_folders_of_the_sizes_are_the_folders_of_the_files() -> None:
    folders = tier_folders(registry.FAMILIES)
    for spec in registry.FAMILIES:
        for tier in spec.tiers:
            for file in tier.files:
                assert comfy_folder(file) in folders


def test_the_sizes_of_a_family_need_more_memory_as_they_grow() -> None:
    for spec in registry.FAMILIES:
        needs = [tier.min_memory_gb for tier in spec.tiers]
        assert needs == sorted(needs), spec.id
