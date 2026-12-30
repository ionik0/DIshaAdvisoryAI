"""Model files: pinned, hash-checked, and a failed check stops a production start.

The last test runs the real models only when they have been downloaded (it never downloads).
"""

import re

import pytest

from app.adapters.onnx import runtime
from app.adapters.onnx.manifest import EMBEDDER, MODELS, Model, ModelFile
from app.core.config import Settings
from app.main import _load_models

pytestmark = pytest.mark.anyio


def test_models_are_pinned_to_a_commit_and_a_hash() -> None:
    for model in MODELS:
        assert re.fullmatch(r"[0-9a-f]{40}", model.revision)
        for file in (model.weights, model.tokenizer):
            assert re.fullmatch(r"[0-9a-f]{64}", file.sha256)
            assert model.url(file).startswith("https://huggingface.co/")


def test_the_embedding_model_is_the_one_the_stored_vectors_came_from() -> None:
    """If this fails you changed the embedding model. Every stored passage must then be embedded
    again, founders' files included: meaning search skips vectors from another model. Plan that
    first, then update this line."""
    assert EMBEDDER.version == "bge-m3@a206e10e995a"


def tiny_model(tmp_path, content: bytes, sha: str) -> Model:
    (tmp_path / "tiny").mkdir()
    (tmp_path / "tiny" / "model.onnx").write_bytes(content)
    file = ModelFile("onnx/model.onnx", sha, len(content))
    return Model("tiny", "x/y", "0" * 40, "MIT", weights=file, tokenizer=file)


def test_a_missing_file_is_refused(tmp_path) -> None:
    model = Model("tiny", "x/y", "0" * 40, "MIT", ModelFile("a.onnx", "0" * 64, 1),
                  ModelFile("t.json", "0" * 64, 1))
    with pytest.raises(runtime.ModelFileError, match="missing"):
        runtime._verified(model, tmp_path, "weights")


def test_a_changed_file_is_refused(tmp_path) -> None:
    model = tiny_model(tmp_path, b"tampered", "0" * 64)
    with pytest.raises(runtime.ModelFileError, match="pinned hash"):
        runtime._verified(model, tmp_path, "weights")


def test_a_matching_file_is_accepted(tmp_path) -> None:
    sha = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"  # "hello"
    model = tiny_model(tmp_path, b"hello", sha)
    assert runtime._verified(model, tmp_path, "weights").name == "model.onnx"


async def test_missing_models_stop_production_but_not_development(tmp_path) -> None:
    production = Settings(_env_file=None, app_env="production", kb_api_key="k" * 40,
                          db_kb_dsn="x", db_kb_read_user="r", db_kb_read_password="p",
                          db_kb_write_user="w", db_kb_write_password="p", models_dir=tmp_path)
    with pytest.raises(runtime.ModelFileError):
        await _load_models(production)
    development = Settings(_env_file=None, app_env="development", models_dir=tmp_path)
    assert await _load_models(development) is None


def _downloaded() -> bool:
    models_dir = Settings(_env_file=None).models_dir
    return all(m.local(models_dir, f).is_file() for m in MODELS for f in (m.weights, m.tokenizer))


@pytest.mark.skipif(not _downloaded(), reason="models not downloaded")
async def test_real_models_rank_the_relevant_passage_first() -> None:
    engines = runtime.load_engines(Settings(_env_file=None, app_env="development"))
    vectors = await engines.embedder.embed(["How do I price my SaaS product?"])
    assert len(vectors[0]) == 1024
    scores = await engines.reranker.score("How do I price my SaaS product?", [
        "Monsoon rainfall in Kerala was heavy this year.",
        "Price a SaaS product on the value it creates; test two or three price points.",
    ])
    assert scores[1] > 0.5 > scores[0]
