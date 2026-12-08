"""The error log: one file, errors only, capped at 5 MiB.

There is no access log and there are no rotated siblings. When the file
would grow past the cap it is truncated to zero and the new record is
written, so the log never holds more than the cap.

Every record is sanitized on the way out: no prompt, no file name, no
artifact path, no key, no Authorization header, no provider body and no
base64 data may reach it.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from studio_mac.config import Settings
from studio_mac.errors import sanitize_text

#: The cap on the error log.
MAX_ERROR_LOG_BYTES = 5 * 1024 * 1024

#: The logger the product writes through.
LOGGER_NAME = "studio_mac"


class ErrorLogHandler(logging.Handler):
    """Writes error records to one file, truncating it when it grows too big."""

    def __init__(self, path: Path) -> None:
        super().__init__(level=logging.ERROR)
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)

    @property
    def path(self) -> Path:
        return self._path

    def format(self, record: logging.LogRecord) -> str:
        return sanitize_text(super().format(record), limit=4000)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._write(self.format(record))
        except Exception:  # noqa: BLE001 - a log must never break the product
            self.handleError(record)

    def _write(self, text: str) -> None:
        data = (text.rstrip("\n") + "\n").encode("utf-8", errors="replace")
        try:
            size = self._path.stat().st_size
        except OSError:
            size = 0
        if size + len(data) > MAX_ERROR_LOG_BYTES:
            self._path.write_bytes(b"")
        with self._path.open("ab") as handle:
            handle.write(data)


def setup_error_logging(settings: Settings) -> ErrorLogHandler:
    """Install the error handler. Nothing else is written to disk."""

    handler = ErrorLogHandler(settings.error_log)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    root = logging.getLogger()
    for existing in list(root.handlers):
        if isinstance(existing, ErrorLogHandler):
            root.removeHandler(existing)
    root.addHandler(handler)
    return handler


def get_logger(name: str = LOGGER_NAME) -> logging.Logger:
    return logging.getLogger(name)


# --------------------------------------------------------------------------
# what the operator may do with the log
# --------------------------------------------------------------------------


def log_metadata(path: Path) -> dict[str, Any]:
    """Where the log is, how big it is, and when it last grew."""

    size = 0
    modified: str | None = None
    try:
        stat = Path(path).stat()
        size = int(stat.st_size)
        modified = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()
    except OSError:
        pass
    return {"path": str(path), "size_bytes": size, "modified_at": modified}


def read_log(path: Path) -> str:
    """The log, as it may be shown or downloaded.

    The records were sanitized when they were written, and they are
    sanitized again on the way out: no path, no key and no prompt.
    """

    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    return sanitize_text(text, limit=0)


def clear_log(path: Path) -> int:
    """Empty the log and say how big it was."""

    target = Path(path)
    try:
        size = int(target.stat().st_size)
    except OSError:
        size = 0
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"")
    return size
