"""The runtime env file: where it may live, what it may hold, and how it
is written.

Nothing here reaches the network. Every file is written inside a temporary
folder, and the folder that plays the operator's home is a temporary folder
too.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from studio_mac.config import (
    RUNTIME_ENV_HEADER,
    RUNTIME_FIELDS,
    RUNTIME_FIELD_BY_NAME,
    atomic_write,
    parse_env_file,
    read_runtime_values,
    render_env_file,
    runtime_defaults,
    runtime_env_path,
    stale_pointer,
    validate_env_value,
)
from studio_mac.errors import StudioMacError


# --------------------------------------------------------------------------
# the env file
# --------------------------------------------------------------------------


def test_the_file_starts_with_a_header_and_sorts_its_names() -> None:
    text = render_env_file({
        "STUDIO_MAC_QUEUE_LIMIT": "20",
        "STUDIO_MAC_COMFY_ENABLED": "1",
    })
    lines = text.splitlines()
    assert lines[0] == RUNTIME_ENV_HEADER
    assert lines[1:] == ["STUDIO_MAC_COMFY_ENABLED=1", "STUDIO_MAC_QUEUE_LIMIT=20"]
    assert text.endswith("\n")


def test_only_the_names_this_mac_knows_are_written() -> None:
    text = render_env_file({
        "STUDIO_MAC_QUEUE_LIMIT": "20",
        "SOMETHING_ELSE": "hello",
        "MINIMAX_API_KEY": "never-written",
    })
    assert "SOMETHING_ELSE" not in text
    assert "MINIMAX_API_KEY" not in text
    assert "never-written" not in text


def test_a_value_may_not_carry_a_line_break_or_a_null() -> None:
    for bad in ("a\nb", "a\rb", "a\x00b"):
        with pytest.raises(StudioMacError):
            render_env_file({"STUDIO_MAC_COMFY_URL": bad})


def test_the_file_is_read_as_data_and_never_as_shell() -> None:
    text = "\n".join([
        "# a comment",
        "",
        "STUDIO_MAC_QUEUE_LIMIT=20",
        "STUDIO_MAC_IMPORT_ALLOW_HOSTS=a=1=b",
        "NOT_A_NAME=5",
        "STUDIO_MAC_IMPORT_ALLOW_HOSTS = spaced ",
    ])
    found = parse_env_file(text)
    assert found["STUDIO_MAC_QUEUE_LIMIT"] == "20"
    assert found["STUDIO_MAC_IMPORT_ALLOW_HOSTS"] == "a=1=b"
    assert "NOT_A_NAME" not in found


def test_a_name_is_split_at_its_first_equal_sign() -> None:
    assert parse_env_file("STUDIO_MAC_IMPORT_ALLOW_HOSTS=a=b=c") == {
        "STUDIO_MAC_IMPORT_ALLOW_HOSTS": "a=b=c"
    }


def test_every_name_has_a_shipped_value() -> None:
    values = runtime_defaults()
    for field in RUNTIME_FIELDS:
        assert field.name in values
        assert values[field.name] == field.default


def test_a_switch_is_on_or_off_and_nothing_else() -> None:
    field = RUNTIME_FIELD_BY_NAME["STUDIO_MAC_COMFY_ENABLED"]
    assert validate_env_value(field, "yes") == "1"
    assert validate_env_value(field, "OFF") == "0"
    with pytest.raises(StudioMacError):
        validate_env_value(field, "maybe")


def test_a_number_may_not_leave_its_range() -> None:
    queue = RUNTIME_FIELD_BY_NAME["STUDIO_MAC_QUEUE_LIMIT"]
    assert validate_env_value(queue, "30") == "30"
    with pytest.raises(StudioMacError):
        validate_env_value(queue, "31")
    with pytest.raises(StudioMacError):
        validate_env_value(queue, "0")
    floor = RUNTIME_FIELD_BY_NAME["STUDIO_MAC_DISK_FLOOR_GB"]
    with pytest.raises(StudioMacError):
        validate_env_value(floor, "1")


def test_a_private_address_is_accepted_and_a_public_one_is_not() -> None:
    """The picture service may be on the operator's own network."""

    field = RUNTIME_FIELD_BY_NAME["STUDIO_MAC_COMFY_URL"]
    assert validate_env_value(field, "http://127.0.0.1:8188") == "http://127.0.0.1:8188"
    assert validate_env_value(field, "http://10.0.1.4:8188") == "http://10.0.1.4:8188"
    assert validate_env_value(field, "http://100.64.0.1:8188") == "http://100.64.0.1:8188"
    with pytest.raises(StudioMacError):
        validate_env_value(field, "http://example.com:8188")


def test_the_auth_header_is_a_name_and_never_a_secret() -> None:
    field = RUNTIME_FIELD_BY_NAME["STUDIO_MAC_COMFY_AUTH_HEADER"]
    assert validate_env_value(field, "Authorization") == "Authorization"
    assert validate_env_value(field, "X-Comfy-Token") == "X-Comfy-Token"
    with pytest.raises(StudioMacError):
        validate_env_value(field, "not a header name")
    with pytest.raises(StudioMacError):
        validate_env_value(field, "Bad: Name")


def test_the_token_never_reaches_the_runtime_file() -> None:
    """The token lives in the keychain: the file never carries it."""

    text = render_env_file(runtime_defaults())
    assert "COMFYUI_AUTH_TOKEN" not in text
    assert "STUDIO_MAC_COMFY_AUTH_HEADER=Authorization" in text


def test_the_public_switch_is_not_a_setting_of_the_screen() -> None:
    """A public picture service is allowed in the environment only."""

    names = {field.name for field in RUNTIME_FIELDS}
    assert "STUDIO_MAC_COMFY_ALLOW_PUBLIC" not in names
    assert "STUDIO_MAC_COMFY_ALLOW_PUBLIC" not in render_env_file(runtime_defaults())


def test_an_address_of_the_runtime_file_must_be_an_address() -> None:
    field = RUNTIME_FIELD_BY_NAME["STUDIO_MAC_MINIMAX_IMAGE_URL"]
    assert validate_env_value(field, "https://example.com/api") == \
        "https://example.com/api"
    with pytest.raises(StudioMacError):
        validate_env_value(field, "not-an-address")


# --------------------------------------------------------------------------
# the atomic write
# --------------------------------------------------------------------------


def test_a_written_file_is_private_to_its_owner(tmp_path: Path) -> None:
    target = tmp_path / "runtime.env"
    atomic_write(target, "hello\n", mode=0o600)
    assert target.read_text(encoding="utf-8") == "hello\n"
    assert oct(target.stat().st_mode)[-3:] == "600"


def test_a_failed_write_leaves_the_old_file_alone(tmp_path: Path) -> None:
    target = tmp_path / "runtime.env"
    atomic_write(target, "first\n", mode=0o600)

    class Boom(Exception):
        pass

    def explode(*args, **kwargs):
        raise Boom()

    original = os.replace
    os.replace = explode
    try:
        with pytest.raises(Boom):
            atomic_write(target, "second\n", mode=0o600)
    finally:
        os.replace = original
    assert target.read_text(encoding="utf-8") == "first\n"
    leftovers = [name for name in os.listdir(tmp_path) if name.endswith(".tmp")]
    assert leftovers == []


# --------------------------------------------------------------------------
# where the file lives
# --------------------------------------------------------------------------


def test_the_file_lives_in_the_data_root(tmp_path: Path) -> None:
    assert runtime_env_path(tmp_path) == tmp_path / "connectors.env"


def test_a_pointer_that_is_left_over_is_not_read(tmp_path: Path) -> None:
    """The pointer that used to say where the file lives is ignored."""

    pointer = stale_pointer(tmp_path)
    pointer.parent.mkdir(parents=True, exist_ok=True)
    pointer.write_text("/nowhere/at/all.env\n", encoding="utf-8")
    assert runtime_env_path(tmp_path) == tmp_path / "connectors.env"


def test_the_values_of_the_file_are_read_over_the_shipped_ones(tmp_path: Path) -> None:
    target = tmp_path / "connectors.env"
    target.write_text(
        RUNTIME_ENV_HEADER + "\nSTUDIO_MAC_QUEUE_LIMIT=20\n", encoding="utf-8"
    )
    values = read_runtime_values(target)
    assert values["STUDIO_MAC_QUEUE_LIMIT"] == "20"
    assert values["STUDIO_MAC_COMFY_ENABLED"] == "1"


def test_a_damaged_value_in_the_file_is_passed_over(tmp_path: Path) -> None:
    target = tmp_path / "connectors.env"
    target.write_text("STUDIO_MAC_QUEUE_LIMIT=lots\n", encoding="utf-8")
    values = read_runtime_values(target)
    assert values["STUDIO_MAC_QUEUE_LIMIT"] == "12"
