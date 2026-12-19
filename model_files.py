"""Fetch pinned MiniLM files explicitly. The service never downloads models."""

import argparse
import hashlib
import os
import shutil
import tempfile
from pathlib import Path
from urllib.request import urlopen

REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
URL = (
    f"https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/{REVISION}/"
)
RERANK_URL = "https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2/resolve/233902d25c440f23af6f7d6e94d2946bac0bee0a/"
RERANK_FILES = {"rerank.json": "tokenizer.json", "rerank.onnx": "onnx/model.onnx"}
NLI_URL = "https://huggingface.co/Xenova/nli-deberta-v3-xsmall/resolve/2a4f614a701367a02d51389039afc998faeda637/"
NLI_FILES = {"nli.json": "tokenizer.json", "nli.onnx": "onnx/model_quantized.onnx"}
BENCHMARK_FILES = {
    "nli.json": "a86f883318afa11c8c10466f1bf4efaeb6ded28a52cbe57217a8fa0d0a2a87df",
    "nli.onnx": "3fac2500c45c75af42c7711de0d1b93d59577456100208be0dc1f9e8811946b6",
    "model_quint8_avx2.onnx": "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21",
}
FILES = {
    "rerank.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "rerank.onnx": "5d3e70fd0c9ff14b9b5169a51e957b7a9c74897afd0a35ce4bd318150c1d4d4a",
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
    "model.onnx": "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452",
}


def verified(path, digest):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def local_file(name, download=False):
    """Only the explicit setup command can fetch or repair a model."""
    digest = (FILES | BENCHMARK_FILES)[name]
    folder = Path(
        os.getenv("FAQ_MODELS", Path.home() / ".cache" / "alcovia" / REVISION)
    )
    path = folder / name
    if verified(path, digest):
        return path
    if not download:
        raise OSError(
            f"Missing or damaged {name}. Run uv run --locked --extra semantic python model_files.py"
        )
    folder.mkdir(exist_ok=True, parents=True)
    if name in RERANK_FILES:
        url = RERANK_URL + RERANK_FILES[name]
    elif name in NLI_FILES:
        url = NLI_URL + NLI_FILES[name]
    else:
        url = URL + ("onnx/" if name.endswith(".onnx") else "") + name
    # An interrupted download must never replace a working model.
    print(f"Downloading {name}", flush=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        pending = Path(temp) / name
        with urlopen(url, timeout=120) as response, pending.open("wb") as output:
            shutil.copyfileobj(response, output)
        if not verified(pending, digest):
            raise OSError(f"Unexpected digest for {name}")
        pending.replace(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--all", action="store_true", help="Include the historical benchmark models"
    )
    parser.add_argument(
        "--serve", action="store_true", help="Start the local API with reranking"
    )
    args = parser.parse_args()
    for file in FILES | BENCHMARK_FILES if args.all else FILES:
        print(local_file(file, download=True), flush=True)
    if args.serve:
        import uvicorn

        os.environ["FAQ_MODE"] = "rerank"
        uvicorn.run("main:app")
