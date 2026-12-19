"""Compare frozen retrievers with the same service, test cases and grading rules."""

import csv
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
METHODS = {
    "rerank": ("3550cc1", "rerank"),
    "parallel": ("1fd3014", "parallel"),
    "revised": ("d8e6b3a", "lexical"),
    "original": ("32ab263", "lexical"),
    **{
        mode: ("32ab263", mode)
        for mode in ("semantic", "hybrid", "quantized", "verified", "nli")
    },
}


def evaluate_method(revision, mode):
    # Only the retrieval implementation varies between checkouts.
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        for name in ("data", "benchmarks"):
            shutil.copytree(
                ROOT / name, folder / name, ignore=shutil.ignore_patterns("__pycache__")
            )
        for name in ("main.py", "service.py", "contract.py"):
            shutil.copy(ROOT / name, folder)
        files = ["faq.py"]
        if mode != "lexical":
            files.extend(["semantic.py", "model_files.py"])
        for name in files:
            (folder / name).write_bytes(
                subprocess.check_output(["git", "show", f"{revision}:{name}"], cwd=ROOT)
            )
        env = dict(os.environ, FAQ_MODE=mode, FAQ_REQUIRE_MODEL="1", PYTHONUTF8="1")
        result = subprocess.check_output(
            [sys.executable, "-m", "benchmarks.compare"], cwd=folder, env=env
        )
        return json.loads(result)


def run(destination):
    results = {}
    for name, (revision, mode) in METHODS.items():
        report = evaluate_method(revision, mode)
        results[name] = report["cases"]
        print(name, "service", report["service"], flush=True)
        for blind in (False, True):
            counts = Counter(
                c["grade"]
                for c in report["cases"]
                if (c["group"] == "relevance_blind") == blind
            )
            passed = sum(counts[k] for k in ("correct", "declined", "clarified"))
            print("blind" if blind else "historical", passed, dict(counts), flush=True)
    keys = ["group", "caller", "query", "expected", "related"]
    with destination.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(keys + [k for name in results for k in (name, name + " grade")])
        for cases in zip(*results.values(), strict=True):
            fields = [c[k] for c in cases for k in ("actual", "grade")]
            if any(c[k] != cases[0][k] for c in cases for k in keys):
                raise ValueError("Different questions or expectations across runs")
            writer.writerow([cases[0][k] for k in keys] + fields)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
