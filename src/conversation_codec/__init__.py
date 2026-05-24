"""conversation-codec - JSONL save/load for LLM conversations.

A `Codec` writes one JSON object per line and reads them back, so
appends are cheap and partial files are recoverable. Optional features
that stay opt-in:

  - redact: a `Callable[[dict], dict]` runs on each message before encode
            (use `tool-secret-scrubber.scrub` for the common case)
  - fernet: pass `key=...` and messages are symmetrically encrypted with
            `cryptography.fernet`. Each line is `{"fernet": "<token>"}`
            so the format stays JSONL-line-shaped.

    from conversation_codec import Codec

    codec = Codec()
    codec.save(messages, "runs/conv.jsonl")
    loaded = codec.load("runs/conv.jsonl")

    # encrypted at rest
    from cryptography.fernet import Fernet
    key = Fernet.generate_key()
    secure = Codec(key=key)
    secure.save(messages, "runs/secure.jsonl")
    secure.load("runs/secure.jsonl")
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

__version__ = "0.1.0"
__all__ = [
    "Codec",
    "DecodeError",
    "EncryptionUnavailableError",
]


class DecodeError(ValueError):
    """Raised when a JSONL line cannot be decoded."""


class EncryptionUnavailableError(RuntimeError):
    """Raised when encryption is requested but `cryptography` is not installed."""


RedactFn = Callable[[dict], dict]


def _try_import_fernet():
    try:
        from cryptography.fernet import Fernet, InvalidToken

        return Fernet, InvalidToken
    except ImportError as exc:
        raise EncryptionUnavailableError(
            "conversation-codec encryption requires `cryptography`. "
            'Install with: pip install "conversation-codec[encrypt]"'
        ) from exc


@dataclass(frozen=True)
class _FernetCodec:
    fernet: Any

    def encrypt(self, line: str) -> str:
        token = self.fernet.encrypt(line.encode("utf-8")).decode("ascii")
        return json.dumps({"fernet": token}, separators=(",", ":"))

    def decrypt(self, raw: str) -> str:
        obj = json.loads(raw)
        if not isinstance(obj, dict) or "fernet" not in obj:
            raise DecodeError("line is not a fernet envelope")
        try:
            return self.fernet.decrypt(obj["fernet"].encode("ascii")).decode("utf-8")
        except Exception as exc:
            raise DecodeError(f"fernet decrypt failed: {exc}") from exc


class Codec:
    """Save/load conversations to a JSONL file.

    Args:
        redact: optional message-level redact callable. Each message dict
            is passed through `redact` *before* JSON encoding.
        key: optional Fernet key (bytes or str). When set, each line is
            encrypted; reading the file requires the same key.
    """

    def __init__(
        self,
        *,
        redact: RedactFn | None = None,
        key: bytes | str | None = None,
    ) -> None:
        self._redact = redact
        self._fernet: _FernetCodec | None = None
        if key is not None:
            Fernet, _ = _try_import_fernet()
            if isinstance(key, str):
                key = key.encode("ascii")
            self._fernet = _FernetCodec(Fernet(key))

    # ---- save / append --------------------------------------------------

    def save(self, messages: Iterable[dict], path: str | os.PathLike) -> int:
        """Write all messages to `path`. Overwrites any existing file."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        count = 0
        with p.open("w", encoding="utf-8") as f:
            for msg in messages:
                f.write(self._encode_line(msg) + "\n")
                count += 1
        return count

    def append(self, message: dict, path: str | os.PathLike) -> None:
        """Append one message to `path`."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(self._encode_line(message) + "\n")

    # ---- load ----------------------------------------------------------

    def load(self, path: str | os.PathLike) -> list[dict]:
        """Read all messages from `path`. Skips blank lines."""
        p = Path(path)
        out: list[dict] = []
        for n, raw in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
            if not raw.strip():
                continue
            try:
                out.append(self._decode_line(raw))
            except DecodeError:
                raise
            except Exception as exc:
                raise DecodeError(f"line {n}: {exc}") from exc
        return out

    def iter_load(self, path: str | os.PathLike):
        """Yield messages one by one. Cheap on large files."""
        p = Path(path)
        with p.open("r", encoding="utf-8") as f:
            for n, raw in enumerate(f, start=1):
                raw = raw.rstrip("\n")
                if not raw.strip():
                    continue
                try:
                    yield self._decode_line(raw)
                except DecodeError:
                    raise
                except Exception as exc:
                    raise DecodeError(f"line {n}: {exc}") from exc

    # ---- internals -----------------------------------------------------

    def _encode_line(self, msg: dict) -> str:
        if not isinstance(msg, dict):
            raise TypeError(f"message must be dict, got {type(msg).__name__}")
        view = self._redact(msg) if self._redact else msg
        line = json.dumps(view, separators=(",", ":"), ensure_ascii=False)
        if self._fernet:
            line = self._fernet.encrypt(line)
        return line

    def _decode_line(self, raw: str) -> dict:
        if self._fernet:
            raw = self._fernet.decrypt(raw)
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise DecodeError(f"line is not a JSON object: {type(obj).__name__}")
        return obj
