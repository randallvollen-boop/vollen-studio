"""A key of any length is written whole, and never as an argument.

macOS's own password prompt (``security add-generic-password -w`` with no
value) keeps only the first 128 characters it reads, so an OpenAI
``sk-proj-`` key of about 160 characters used to be saved cut short and
refused by the provider. The key now travels inside the one command the
tool reads in interactive mode.
"""

from __future__ import annotations

from studio_mac import keystore


def _unquote(word: str) -> str:
    """Read one double-quoted argument the way the interactive tool does."""

    assert word.startswith('"') and word.endswith('"')
    out, escaped = [], False
    for char in word[1:-1]:
        if escaped:
            out.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        else:
            out.append(char)
    return "".join(out)


def _secret_of(command: bytes) -> str:
    text = command.decode("utf-8")
    assert text.endswith("\n") and text.count("\n") == 1
    return _unquote(text.split(" -w ", 1)[1].rstrip("\n"))


def test_the_key_is_never_an_argument() -> None:
    assert keystore.add_password_arguments("OPENAI_API_KEY") == ("-i",)


def test_a_long_key_is_kept_whole() -> None:
    key = "sk-proj-" + "A1b2C3d4" * 20  # 168 characters, past the 128 cut
    command = keystore.add_password_command("OPENAI_API_KEY", key)
    assert _secret_of(command) == key
    assert len(_secret_of(command)) == 168


def test_quotes_and_backslashes_survive() -> None:
    key = 'sk-x"y\\z' * 20 + "END"
    command = keystore.add_password_command("XAI_API_KEY", key)
    assert _secret_of(command) == key


def test_the_command_names_the_service_and_account() -> None:
    command = keystore.add_password_command("MINIMAX_API_KEY", "abcdefgh").decode()
    assert command.startswith(
        'add-generic-password -U -s "opennanoclaw" -a "MINIMAX_API_KEY" -w "abcdefgh"'
    )
