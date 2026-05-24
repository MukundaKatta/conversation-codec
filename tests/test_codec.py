"""Tests for conversation_codec.Codec."""

from __future__ import annotations

import json

import pytest

from conversation_codec import Codec, DecodeError


SAMPLE = [
    {"role": "system", "content": "You are helpful."},
    {"role": "user", "content": "Hi"},
    {"role": "assistant", "content": "Hello! What can I help with?"},
]


# ---- plain JSONL ---------------------------------------------------------


def test_save_and_load_roundtrip(tmp_path):
    p = tmp_path / "conv.jsonl"
    codec = Codec()
    n = codec.save(SAMPLE, p)
    assert n == 3
    assert codec.load(p) == SAMPLE


def test_save_writes_one_object_per_line(tmp_path):
    p = tmp_path / "conv.jsonl"
    Codec().save(SAMPLE, p)
    raw = p.read_text("utf-8").splitlines()
    assert len(raw) == 3
    assert json.loads(raw[0])["role"] == "system"
    assert json.loads(raw[2])["role"] == "assistant"


def test_append_extends_existing_file(tmp_path):
    p = tmp_path / "conv.jsonl"
    codec = Codec()
    codec.save(SAMPLE, p)
    codec.append({"role": "user", "content": "again"}, p)
    out = codec.load(p)
    assert len(out) == 4
    assert out[-1]["content"] == "again"


def test_save_creates_parent_directories(tmp_path):
    p = tmp_path / "deep" / "nested" / "conv.jsonl"
    Codec().save(SAMPLE, p)
    assert p.exists()


def test_blank_lines_are_skipped(tmp_path):
    p = tmp_path / "conv.jsonl"
    p.write_text(
        '{"role":"user","content":"a"}\n\n{"role":"assistant","content":"b"}\n',
        encoding="utf-8",
    )
    out = Codec().load(p)
    assert [m["role"] for m in out] == ["user", "assistant"]


def test_iter_load_yields_one_at_a_time(tmp_path):
    p = tmp_path / "conv.jsonl"
    Codec().save(SAMPLE, p)
    gen = Codec().iter_load(p)
    assert next(gen)["role"] == "system"
    assert next(gen)["role"] == "user"


def test_invalid_json_raises_decode_error(tmp_path):
    p = tmp_path / "broken.jsonl"
    p.write_text("{not json}\n", encoding="utf-8")
    with pytest.raises(DecodeError):
        Codec().load(p)


def test_non_object_line_raises_decode_error(tmp_path):
    p = tmp_path / "wrong.jsonl"
    p.write_text("[1,2,3]\n", encoding="utf-8")
    with pytest.raises(DecodeError):
        Codec().load(p)


def test_save_rejects_non_dict_message(tmp_path):
    p = tmp_path / "conv.jsonl"
    with pytest.raises(TypeError):
        Codec().save([("not", "a dict")], p)  # type: ignore[list-item]


# ---- redact ---------------------------------------------------------------


def test_redact_runs_on_each_message_before_encode(tmp_path):
    def my_redact(msg):
        if isinstance(msg.get("content"), str):
            return {**msg, "content": msg["content"].replace("secret", "[REDACTED]")}
        return msg

    p = tmp_path / "conv.jsonl"
    codec = Codec(redact=my_redact)
    codec.save([{"role": "user", "content": "this is a secret thing"}], p)
    out = Codec().load(p)
    assert "secret" not in out[0]["content"]
    assert "[REDACTED]" in out[0]["content"]


def test_redact_does_not_mutate_input():
    redacted_calls = []

    def my_redact(msg):
        redacted_calls.append(msg)
        return dict(msg)

    codec = Codec(redact=my_redact)
    msg = {"role": "user", "content": "x"}
    codec._encode_line(msg)
    assert msg == {"role": "user", "content": "x"}
    assert len(redacted_calls) == 1


# ---- fernet encryption ----------------------------------------------------


def test_fernet_roundtrip_when_cryptography_available(tmp_path):
    cryptography = pytest.importorskip("cryptography")
    from cryptography.fernet import Fernet

    key = Fernet.generate_key()
    codec = Codec(key=key)
    p = tmp_path / "secure.jsonl"
    codec.save(SAMPLE, p)

    # Each line should be wrapped in {"fernet": "..."}; the original content
    # should not be on disk.
    on_disk = p.read_text("utf-8")
    assert '"fernet"' in on_disk
    for msg in SAMPLE:
        assert msg["content"] not in on_disk

    assert codec.load(p) == SAMPLE


def test_fernet_wrong_key_raises_decode_error(tmp_path):
    cryptography = pytest.importorskip("cryptography")
    from cryptography.fernet import Fernet

    write = Codec(key=Fernet.generate_key())
    p = tmp_path / "secure.jsonl"
    write.save([{"role": "user", "content": "x"}], p)

    wrong = Codec(key=Fernet.generate_key())
    with pytest.raises(DecodeError):
        wrong.load(p)


def test_fernet_key_can_be_string_too(tmp_path):
    cryptography = pytest.importorskip("cryptography")
    from cryptography.fernet import Fernet

    key_bytes = Fernet.generate_key()
    codec = Codec(key=key_bytes.decode("ascii"))
    p = tmp_path / "secure.jsonl"
    codec.save([{"role": "user", "content": "y"}], p)
    assert codec.load(p)[0]["content"] == "y"
