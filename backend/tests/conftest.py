import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import cli, library, scoring  # noqa: E402


class FakeEmbedder:
    """Deterministic embeddings, no network. A text that mentions "AI" leans
    one way on the second axis, so learned directions have a clear sign.
    Records each call's texts so tests can check the embedding cache."""

    def __init__(self):
        self.calls = []

    def __call__(self, texts, api_key):
        self.calls.append(list(texts))
        return [[1.0, float("AI" in t)] for t in texts]


@pytest.fixture()
def fake_embed(monkeypatch):
    fake = FakeEmbedder()
    monkeypatch.setattr(scoring, "embed", fake)
    return fake


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    """One empty library root, and a cache of its own."""
    path = tmp_path / "library"
    path.mkdir()
    monkeypatch.setenv(library.ROOTS_VAR, str(path))
    monkeypatch.setattr(scoring, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    return path


@pytest.fixture()
def run(capsys):
    """Run the CLI in-process: returns (exit code, stdout, stderr)."""

    def invoke(*argv):
        try:
            code = cli.main(list(argv))
        except SystemExit as exc:  # argparse usage errors
            code = exc.code
        out, err = capsys.readouterr()
        return code, out, err

    return invoke
