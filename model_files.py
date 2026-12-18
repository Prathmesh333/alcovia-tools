"""Fetch pinned MiniLM files explicitly. The service never downloads models."""

import hashlib
import os
from pathlib import Path
from urllib.request import urlopen

REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
URL = (
    f"https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/{REVISION}/"
)
FILES = {
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    "model.onnx": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
    "model_quint8_avx2.onnx": "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21",
}


def local_file(name, download=False):
    folder = Path(
        os.getenv("FAQ_MODELS", Path.home() / ".cache" / "alcovia" / REVISION)
    )
    path = folder / name
    if download and not path.exists():
        folder.mkdir(exist_ok=True, parents=True)
        url = URL + ("onnx/" if name.endswith(".onnx") else "") + name
        with urlopen(url, timeout=120) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != FILES[name]:
            raise OSError(f"Unexpected digest for {name}")
        path.write_bytes(data)
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != FILES[name]:
            raise OSError(f"Unexpected digest for {name}")
    return path


if __name__ == "__main__":
    for file in FILES:
        print(local_file(file, download=True))
