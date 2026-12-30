"""ONNX adapters for the Embedder and Reranker ports: int8 models on CPU, no network.

Model calls block the CPU, so they run in a worker thread (never inside the event loop, Rule 37)
and one at a time per model, which keeps memory flat on the 1 GB-per-model budget.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

from app.adapters.onnx.manifest import EMBEDDER, RERANKER, Model
from app.adapters.onnx.verify import sha256_of
from app.core.config import Settings
from app.core.engines import Engines
from app.core.ports import EMBEDDING_DIMS, Embedder, Reranker

MAX_TOKENS = 512
"""Longest input per text (or per query + passage pair). Chunks are about 330 tokens."""


class ModelFileError(Exception):
    """A model file is missing or does not match its pinned hash."""


class _OnnxModel:
    """One tokenizer and one session, built from verified files."""

    def __init__(self, model: Model, models_dir: Path, threads: int) -> None:
        weights = _verified(model, models_dir, "weights")
        tokenizer = _verified(model, models_dir, "tokenizer")
        self.version = model.version
        self.tokenizer = Tokenizer.from_file(str(tokenizer))
        self.tokenizer.enable_truncation(MAX_TOKENS)
        self.tokenizer.enable_padding()
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(weights), options,
                                            providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.lock = asyncio.Lock()

    def run(self, encodings: list) -> np.ndarray:
        feed = {
            "input_ids": np.array([e.ids for e in encodings], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in encodings], dtype=np.int64),
        }
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.array([e.type_ids for e in encodings], dtype=np.int64)
        return self.session.run(None, feed)[0]


class OnnxEmbedder(Embedder):
    """bge-m3 dense vectors: the first token's state, scaled to length 1."""

    def __init__(self, model: _OnnxModel) -> None:
        self._model = model
        self.version = model.version

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        async with self._model.lock:
            return await asyncio.to_thread(self._embed, list(texts))

    def _embed(self, texts: list[str]) -> list[list[float]]:
        hidden = self._model.run(self._model.tokenizer.encode_batch(texts))
        first = hidden[:, 0, :]
        vectors = first / np.linalg.norm(first, axis=1, keepdims=True)
        if vectors.shape[1] != EMBEDDING_DIMS:
            raise ModelFileError(f"embedder returned {vectors.shape[1]} dims")
        return vectors.astype(np.float32).tolist()


class OnnxReranker(Reranker):
    """bge-reranker-v2-m3: one logit per (query, passage) pair, turned into 0..1."""

    def __init__(self, model: _OnnxModel) -> None:
        self._model = model

    async def score(self, query: str, texts: Sequence[str]) -> list[float]:
        if not texts:
            return []
        async with self._model.lock:
            return await asyncio.to_thread(self._score, query, list(texts))

    def _score(self, query: str, texts: list[str]) -> list[float]:
        pairs = self._model.tokenizer.encode_batch([(query, text) for text in texts])
        logits = self._model.run(pairs).reshape(len(texts), -1)[:, 0]
        return (1.0 / (1.0 + np.exp(-logits))).astype(float).tolist()


def _verified(model: Model, models_dir: Path, which: str) -> Path:
    file = getattr(model, which)
    path = model.local(models_dir, file)
    if not path.is_file():
        raise ModelFileError(f"{model.name}: {path.name} missing; run scripts/download_models.py")
    if path.stat().st_size != file.size or sha256_of(path) != file.sha256:
        raise ModelFileError(f"{model.name}: {path.name} does not match its pinned hash")
    return path


def load_embedder(settings: Settings) -> OnnxEmbedder:
    """The embedder alone (content loading needs no reranker, saving about 1 GB of RAM)."""
    return OnnxEmbedder(_OnnxModel(EMBEDDER, settings.models_dir, settings.model_threads))


def load_engines(settings: Settings) -> Engines:
    """Both models, checked against their pinned hashes. Raises ModelFileError otherwise."""
    return Engines(
        embedder=load_embedder(settings),
        reranker=OnnxReranker(_OnnxModel(RERANKER, settings.models_dir, settings.model_threads)),
    )
