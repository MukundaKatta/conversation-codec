# conversation-codec

[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/conversation-codec.svg)](https://pypi.org/project/conversation-codec/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**Save and load LLM conversations as JSONL. Optional redaction. Optional Fernet encryption.** One file format that survives partial writes, appends cheaply, and stays grep-friendly.

```python
from conversation_codec import Codec

codec = Codec()
codec.save(messages, "runs/conv.jsonl")
codec.append({"role": "user", "content": "another turn"}, "runs/conv.jsonl")
restored = codec.load("runs/conv.jsonl")
```

**Redact before write** (pairs naturally with [`tool-secret-scrubber`](https://github.com/MukundaKatta/tool-secret-scrubber)):

```python
from tool_secret_scrubber import scrub

codec = Codec(redact=scrub)
codec.save(messages, "runs/conv.jsonl")
# every message passes through `scrub()` before hitting disk
```

**Encrypt at rest**:

```python
from cryptography.fernet import Fernet

key = Fernet.generate_key()
codec = Codec(key=key)
codec.save(messages, "runs/secure.jsonl")
codec.load("runs/secure.jsonl")
```

Each line on disk becomes `{"fernet": "<token>"}` so the file is still JSONL — you can grep for `"fernet"`, count lines, and rotate logs the same way you do unencrypted JSONL.

## Why

JSON-blob-per-file persistence breaks the moment you crash mid-write. JSONL doesn't. `conversation-codec` is what you reach for instead of writing this two-screen helper yourself in every LLM project.

Zero hard dependencies. `cryptography` is opt-in via `[encrypt]`.

## Install

```bash
pip install conversation-codec
pip install "conversation-codec[encrypt]"   # to use Fernet
pip install "conversation-codec[scrub]"     # to use the scrubber pairing
```

## API

```python
codec = Codec(
    redact=None,   # Callable[[dict], dict] applied to each message before encode
    key=None,      # Fernet key (bytes or str) for symmetric encryption at rest
)

n      = codec.save(messages, path)         # overwrite, returns count
None   = codec.append(message, path)        # append one
msgs   = codec.load(path)                   # list[dict]
for m in codec.iter_load(path):             # generator, cheap on large files
    ...
```

If a line cannot be decoded (bad JSON, wrong key, not an object), `load`/`iter_load` raise `DecodeError`.

## Companion libraries

- [`tool-secret-scrubber`](https://github.com/MukundaKatta/tool-secret-scrubber) — pass `Codec(redact=scrub)` and your saved conversations are secret-free.
- [`agenttrace`](https://github.com/MukundaKatta/agenttrace) — persist the per-run JSONL trace with the same codec for replay later.

## License

MIT
