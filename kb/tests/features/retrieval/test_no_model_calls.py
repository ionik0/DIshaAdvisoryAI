"""K4: retrieval never calls a language model."""

import ast
from pathlib import Path

# K4: retrieval never calls a language model. Its code (and the web fallback it uses) may reach
# the outside only through ports, so it must not import any model or HTTP client library.
MODEL_LIBRARIES = {"groq", "openai", "anthropic", "litellm", "langchain", "httpx", "requests",
                   "onnxruntime", "tokenizers", "app.adapters"}


def test_retrieval_imports_no_model_or_http_library() -> None:
    app = Path(__file__).resolve().parents[3] / "app" / "features"
    for path in [*(app / "retrieval").glob("*.py"), *(app / "websearch").glob("*.py")]:
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            for name in names:
                assert not any(name == lib or name.startswith(lib + ".")
                               for lib in MODEL_LIBRARIES), f"{path.name} imports {name}"
