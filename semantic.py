"""Optional local MiniLM retrieval. Only the policy text enters the encoder."""

from functools import lru_cache

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from contract import Problem
from model_files import local_file


class Encoder:
    def __init__(self, quantized):
        filename = "model_quint8_avx2.onnx" if quantized else "model.onnx"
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
def encoder(quantized):
    return Encoder(quantized)


@lru_cache(maxsize=8)
def documents(quantized, texts):
    # Cache only visible FAQ text. Caller queries are never cached.
    return encoder(quantized).encode(texts)


class Entailment:
    """Test whether the visible FAQ supports the query's proposed claim."""

    def __init__(self):
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.session = ort.InferenceSession(
            str(local_file("nli.onnx")), opts, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(local_file("nli.json")))

    def score(self, policy, hypothesis):
        premise = policy.row["question"] + " " + policy.row["answer"]
        tokens = self.tokenizer.encode(premise, hypothesis)
        if len(tokens.ids) > 512:
            return 0.0
        inputs = {
            "input_ids": np.array([tokens.ids], dtype=np.int64),
            "attention_mask": np.array([tokens.attention_mask], dtype=np.int64),
        }
        # The pinned model orders labels as contradiction, entailment, neutral.
        logits = self.session.run(None, inputs)[0][0]
        weights = np.exp(logits - logits.max())
        return float(weights[1] / weights.sum())


@lru_cache(maxsize=1)
def verifier():
    return Entailment()


class VectorIndex:
    def __init__(self, mode, policies):
        if mode not in ("semantic", "hybrid", "quantized", "verified", "nli"):
            raise ValueError("Unknown FAQ_MODE")
        self.mode = mode
        self.verifier = verifier() if mode == "nli" else None
        self.policies = policies
        quantized = mode == "quantized"
        self.model = encoder(quantized)
        self.questions = documents(
            quantized, tuple(p.row["question"] for p in policies)
        )
        self.answers = documents(quantized, tuple(p.row["answer"] for p in policies))

    def similarities(self, query):
        vector = self.model.encode([query])[0]
        questions = self.questions @ vector
        answers = self.answers @ vector
        return np.maximum(questions, 0.35 * questions + 0.65 * answers)

    def shortlist(self, query):
        """Retrieve candidates without deciding whether any policy applies."""
        if len(query) > 240:
            return []
        scores = self.similarities(query)
        return [(self.policies[i], float(scores[i])) for i in np.argsort(-scores)[:3]]

    def select(self, query, words=None):
        # Do not let a truncated query hide a constraint at the end.
        if not self.policies or len(query) > 240:
            raise Problem("not_found", "No FAQ answers this question.")
        scores = self.similarities(query)
        if words is not None:
            coverage = np.array(
                [len(words & p.evidence) / max(1, len(words)) for p in self.policies]
            )
            scores = 0.85 * scores + 0.15 * coverage
        top = np.argsort(-scores)
        best = top[0]
        policy = self.policies[best]
        if self.mode == "quantized":
            # A synonym can replace a question term. An extra qualifier needs evidence.
            missing = words - policy.evidence
            if (
                len(missing) > 1
                or not words & policy.evidence
                or any(w.isnumeric() for w in missing)
                or (missing and not policy.question - words)
            ):
                raise Problem("not_found", "No FAQ answers this question.")
        # Fix the operating points before evaluating the held-out questions.
        threshold = {"semantic": 0.50, "hybrid": 0.72, "quantized": 0.78}[self.mode]
        if scores[best] < threshold:
            raise Problem("not_found", "No FAQ answers this question.")
        if len(top) > 1 and scores[best] - scores[top[1]] < 0.05:
            raise Problem("needs_clarification", "Which program topic do you mean?")
        return policy
