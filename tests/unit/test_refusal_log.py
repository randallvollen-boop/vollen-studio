"""The refusal log: for the operator alone, and for nothing else.

The log holds one short line per refusal: the time, the provider, the
job and the code the provider named. Nothing of the prompt and nothing
of the body of the answer is ever written down.
"""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from studio_mac import refusal_log
from studio_mac import host
from studio_mac.connectors.base import provider_error, refusal_code_of


@pytest.fixture
def log_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Inject a test-only path, never the operator's real Logs folder."""

    path = tmp_path / "system-logs" / "Vollen Studio" / "refusals.log"
    monkeypatch.setattr(refusal_log, "log_path", lambda: path)
    return path


def test_the_log_lives_at_the_injected_test_path(log_file: Path) -> None:
    path = refusal_log.log_path()
    assert path == log_file
    assert path.name == "refusals.log"
    assert "studio-mac" not in str(path)
    assert "ai-media-stack" not in str(path)


def test_the_macos_log_path_is_fixed_and_server_chosen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The production rule has no request or setting input."""

    monkeypatch.setattr(host, "is_windows", lambda: False)
    monkeypatch.setattr(host, "is_macos", lambda: True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    assert refusal_log.log_path() == (
        tmp_path / "Library" / "Logs" / "Vollen Studio" / "refusals.log"
    )


def test_the_log_is_for_the_operator_alone(log_file: Path) -> None:
    path = refusal_log.ensure_file()
    assert path.is_file()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


def test_the_log_never_follows_a_file_symlink(log_file: Path, tmp_path: Path) -> None:
    log_file.parent.mkdir(parents=True)
    target = tmp_path / "other-file"
    target.write_text("keep this", encoding="utf-8")
    log_file.symlink_to(target)
    with pytest.raises(OSError):
        refusal_log.ensure_file()
    assert target.read_text(encoding="utf-8") == "keep this"


def test_one_refusal_is_one_short_line(log_file: Path) -> None:
    assert refusal_log.append(
        provider="civitai", job_id="job-1", code="content_policy"
    ) is True
    lines = refusal_log.log_path().read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["provider"] == "civitai"
    assert record["job_id"] == "job-1"
    assert record["code"] == "content_policy"
    assert record["at"]


def test_the_lines_are_appended_and_never_carry_a_path(log_file: Path) -> None:
    refusal_log.append(provider="one", job_id="job-1", code="a")
    refusal_log.append(provider="two", job_id="job-2", code="b")
    lines = refusal_log.log_path().read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    for line in lines:
        record = json.loads(line)
        assert set(record) == {"at", "provider", "job_id", "code"}
        assert str(log_file.parent) not in line


@pytest.mark.parametrize(
    ("provider", "job_id", "code"),
    [
        ("p" * 65, "job-1", "policy"),
        ("provider", "j" * 65, "policy"),
        ("provider", "job-1", "c" * 65),
        ("https://provider.invalid", "job-1", "policy"),
        ("provider", "the job prompt", "policy"),
        ("provider", "job-1", "the picture was refused"),
    ],
)
def test_unsafe_or_long_values_are_not_written(
    log_file: Path, provider: str, job_id: str, code: str
) -> None:
    assert refusal_log.append(provider=provider, job_id=job_id, code=code) is False
    assert not log_file.exists()


def test_only_an_allowlisted_field_is_read() -> None:
    assert refusal_code_of({"error": {"code": "content_policy"}}) == "content_policy"
    assert refusal_code_of({"error": {"type": "safety"}}) == "safety"
    assert refusal_code_of({"error": {"reason": "policy"}}) == "policy"
    assert refusal_code_of({"finish_reason": "content_filter"}) == "content_filter"
    assert refusal_code_of({"error": {"message": "safety"}}) is None
    assert refusal_code_of({"detail": "policy"}) is None
    assert refusal_code_of({"prompt": "content_policy"}) is None


def test_a_sentence_is_not_a_code() -> None:
    """A provider may answer with a sentence, and a sentence may carry
    the prompt back. Only a code is kept."""

    assert refusal_code_of({"error": {"code": "the picture was refused"}}) is None
    assert refusal_code_of({"error": {"reason": "your prompt was too long"}}) is None
    assert refusal_code_of({"error": {"code": "x" * 200}}) is None


def test_a_refusal_keeps_its_code_out_of_the_error() -> None:
    """The code is private: it is not in the body of the error."""

    document = {
        "error": {
            "code": "safety_violation",
            "message": "the prompt was about a person in a hat",
        }
    }
    error = provider_error(400, document)
    assert error.code == "connector_declined"
    assert error.provider_refusal_code == "safety_violation"
    body = error.body().model_dump()
    assert "safety_violation" not in str(body)
    assert "prompt" not in str(body)


def test_a_failure_that_is_not_a_refusal_keeps_no_code() -> None:
    error = provider_error(401, {"error": {"code": "invalid_api_key"}})
    assert error.code == "connector_unauthorized"
    assert error.provider_refusal_code is None


def test_the_opener_is_a_fixed_list_and_never_a_shell(log_file: Path) -> None:
    command = refusal_log.opener_command(refusal_log.log_path())
    assert command[0] in ("/usr/bin/open", "notepad.exe")
    assert str(refusal_log.log_path()) in command
    assert "sh" not in command
    assert "-c" not in command


def test_recent_returns_time_provider_and_code_newest_first(log_file: Path) -> None:
    assert refusal_log.append(provider="venice", job_id="job-1", code="content_policy")
    assert refusal_log.append(provider="xai_grok", job_id="job-2", code="moderation")

    recent = refusal_log.recent()

    assert [item["provider"] for item in recent] == ["xai_grok", "venice"]
    assert set(recent[0]) == {"at", "provider", "code", "job_id"}
    assert recent[0]["job_id"] == "job-2"


def test_recent_skips_lines_that_append_would_not_write(log_file: Path) -> None:
    refusal_log.ensure_file()
    with open(log_file, "a", encoding="utf-8") as handle:
        handle.write("not json\n")
        handle.write(json.dumps({"at": "2026-11-24T12:00:00+00:00", "provider": "venice",
                                 "job_id": "j", "code": "a prompt with spaces"}) + "\n")
        handle.write(json.dumps({"at": "yesterday", "provider": "venice", "job_id": "j", "code": "x"}) + "\n")

    assert refusal_log.recent() == []


def test_recent_is_empty_without_a_log(log_file: Path) -> None:
    assert refusal_log.recent() == []
