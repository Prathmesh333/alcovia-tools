"""Check offline startup and model integrity without downloading weights."""

import hashlib
from io import BytesIO

import pytest

import model_files


def test_explicit_setup_repairs_cache_and_rejects_corrupt_files(tmp_path, monkeypatch):
    monkeypatch.setenv("FAQ_MODELS", str(tmp_path))
    name = "rerank.onnx"
    path = tmp_path / name
    path.write_bytes(b"incomplete")
    monkeypatch.setitem(model_files.FILES, name, hashlib.sha256(b"valid").hexdigest())
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        return BytesIO(b"invalid" if len(calls) == 1 else b"valid")

    monkeypatch.setattr(model_files, "urlopen", fetch)
    with pytest.raises(OSError, match="Missing or damaged"):
        model_files.local_file(name)
    assert not calls
    with pytest.raises(OSError, match="digest"):
        model_files.local_file(name, download=True)
    assert path.read_bytes() == b"incomplete"
    assert model_files.local_file(name, download=True).read_bytes() == b"valid"
    assert model_files.local_file(name) == path
    assert model_files.local_file(name, download=True) == path
    assert len(calls) == 2
