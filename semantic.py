"""Optional local MiniLM retrieval. Encode queries locally and cache only policy vectors."""

from functools import lru_cache

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from model_files import local_file


class Encoder:
    def __init__(self):
        filename = "model.onnx"
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(local_file(filename)), opts, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(local_file("tokenizer.json")))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.enable_padding()

    def encode(self, texts):
        tokens = self.tokenizer.encode_batch(texts)
        ids = np.array([t.ids for t in tokens], dtype=np.int64)
        mask = np.array([t.attention_mask for t in tokens], dtype=np.int64)
        hidden = self.session.run(
            None,
            {
                "input_ids": ids,
                "attention_mask": mask,
                "token_type_ids": np.zeros_like(ids),
            },
        )[0]
        # Ignore padding, then normalize each vector for cosine similarity.
        pooled = (hidden * mask[:, :, None].astype(np.float32)).sum(axis=1)
        return pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)


@lru_cache(maxsize=2)
def encoder():
    return Encoder()


@lru_cache(maxsize=8)
def documents(texts):
    # Cache only visible FAQ text. Caller queries are never cached.
    return encoder().encode(texts)


class VectorIndex:
    def __init__(self, policies):
        self.policies = policies
        self.questions = documents(tuple(p.row["question"] for p in policies))
        self.answers = documents(tuple(p.row["answer"] for p in policies))

    def rank(self, query):
        vector = encoder().encode([query])[0]
        questions = self.questions @ vector
        answers = self.answers @ vector
        scores = np.maximum(questions, 0.35 * questions + 0.65 * answers)
        return [(float(scores[i]), self.policies[i]) for i in np.argsort(-scores)]


class CrossEncoder:
    """Score the query and each candidate together in one local batch."""

    def __init__(self):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.session = ort.InferenceSession(
            str(local_file("rerank.onnx")), opts, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(local_file("rerank.json")))
        self.tokenizer.enable_padding()

    def rank(self, query, candidates):
        pairs = [
            (query, p.row["question"] + " " + p.row["answer"]) for _, p in candidates
        ]
        batch = self.tokenizer.encode_batch(pairs)
        if any(len(t.ids) > 512 for t in batch):
            return []
        inputs = {
            "input_ids": np.array([t.ids for t in batch], dtype=np.int64),
            "attention_mask": np.array(
                [t.attention_mask for t in batch], dtype=np.int64
            ),
            "token_type_ids": np.array([t.type_ids for t in batch], dtype=np.int64),
        }
        scores = self.session.run(None, inputs)[0].reshape(-1)
        ranked = [
            (float(score), sim, p)
            for score, (sim, p) in zip(scores, candidates, strict=True)
        ]
        return sorted(ranked, key=lambda item: item[0], reverse=True)


@lru_cache(maxsize=1)
def cross_encoder():
    return CrossEncoder()
