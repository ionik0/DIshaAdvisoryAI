"""The two models, pinned to an exact repository commit and file hash (supply chain, K-rule).

A file is used only if its SHA-256 matches; a new model version means changing this file in a
reviewed change. Both are int8 ONNX exports of the BAAI models, run on CPU.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ModelFile:
    path: str  # inside the repository
    sha256: str
    size: int


@dataclass(frozen=True)
class Model:
    name: str  # folder under the models directory
    repo: str
    revision: str  # Hugging Face commit
    licence: str
    weights: ModelFile
    tokenizer: ModelFile

    @property
    def version(self) -> str:
        """Name plus the start of the weights' hash: changes whenever the model file does."""
        return f"{self.name}@{self.weights.sha256[:12]}"

    def url(self, file: ModelFile) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{file.path}"

    def local(self, models_dir: Path, file: ModelFile) -> Path:
        return models_dir / self.name / Path(file.path).name


EMBEDDER = Model(
    name="bge-m3",
    repo="Xenova/bge-m3",
    revision="4de13258303883538bd53b696b452bf8099f0858",
    licence="MIT",
    weights=ModelFile("onnx/model_int8.onnx",
                      "a206e10e995aa2a833924bcd725ba5dd6c3425cd34bac3cf2b5677cd2a1c51d6",
                      568_456_694),
    tokenizer=ModelFile("tokenizer.json",
                        "6710678b12670bc442b99edc952c4d996ae309a7020c1fa0096dd245c2faf790",
                        17_082_821),
)

RERANKER = Model(
    name="bge-reranker-v2-m3",
    repo="onnx-community/bge-reranker-v2-m3-ONNX",
    revision="6f5ff65298512715a1e669753bc754d2bc8f367b",
    licence="Apache-2.0 (BAAI/bge-reranker-v2-m3)",
    weights=ModelFile("onnx/model_int8.onnx",
                      "912fc1215c2dbff6499700534bd8d31253af01573861abbfc43afd1fab6cce5d",
                      570_727_094),
    tokenizer=ModelFile("tokenizer.json",
                        "8bf8afbfd11306bd872018c53bfdf2e160a56f8edbcf49933324404791c148d3",
                        17_082_900),
)

MODELS = (EMBEDDER, RERANKER)
