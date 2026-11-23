"""Embeddings and the learned human-vs-AI direction."""

import hashlib
import json
import math
import os
from statistics import median

import requests

from .paths import CACHE_DIR, REPO_ROOT

MODEL = "openai/text-embedding-3-small"
REQUEST_TIMEOUT = 30


class EmbeddingError(RuntimeError):
    """The embedding provider failed or is unreachable."""


class DirectionError(RuntimeError):
    """The pairs on file do not define a usable direction."""


def load_api_key() -> str:
    if os.environ.get("OPENROUTER_API_KEY"):
        return os.environ["OPENROUTER_API_KEY"]
    env_path = REPO_ROOT / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("OPENROUTER_API_KEY"):
                return line.split("=", 1)[1].strip()
    raise EmbeddingError("No OPENROUTER_API_KEY found (env var or .env)")


def embed(texts: list[str], api_key: str) -> list[list[float]]:
    try:
        res = requests.post(
            "https://openrouter.ai/api/v1/embeddings",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={"model": MODEL, "input": texts},
            timeout=REQUEST_TIMEOUT,
        )
        body = res.json()
    except (requests.RequestException, ValueError) as exc:
        raise EmbeddingError(f"Embedding provider unreachable: {exc}") from exc
    if not res.ok:
        raise EmbeddingError(
            body.get("error", {}).get(
                "message", f"The scoring service returned {res.status_code}."
            )
        )
    rows = body.get("data")
    if not isinstance(rows, list) or len(rows) != len(texts):
        raise EmbeddingError("The scoring service returned an unexpected response.")
    return [d["embedding"] for d in sorted(rows, key=lambda d: d["index"])]


def dot(u: list[float], v: list[float]) -> float:
    return sum(x * y for x, y in zip(u, v))


def embedding_key(text: str) -> str:
    return hashlib.sha256((MODEL + "\n" + text).encode("utf-8")).hexdigest()


def embed_cached(texts: list[str], api_key: str) -> list[list[float]]:
    """embed, through a cache file keyed by model and text, so editing one
    example re-embeds only that text. An unreadable cache starts over."""
    path = CACHE_DIR / "embeddings.json"
    try:
        cache = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    keys = [embedding_key(t) for t in texts]
    missing = list(dict.fromkeys(t for t, k in zip(texts, keys) if k not in cache))
    if missing:
        cache.update(zip(map(embedding_key, missing), embed(missing, api_key)))
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".tmp")
        partial.write_text(json.dumps(cache), encoding="utf-8")
        partial.replace(path)
    return [cache[k] for k in keys]


def unit_of(vector: list[float]) -> list[float]:
    length = math.hypot(*vector)
    if length == 0.0:
        # The pairs' two versions embed identically (typically because the
        # texts are the same), so there is no axis. The fix is to edit them.
        raise DirectionError(
            "The examples don't differ enough from their AI versions to learn from."
        )
    return [x / length for x in vector]


def learn_direction(pairs: list[tuple[str, str]], api_key: str) -> dict:
    texts = [t for ai, human in pairs for t in (ai, human)]
    vectors = embed_cached(texts, api_key)
    return direction_from_vectors(vectors[0::2], vectors[1::2])


def direction_from_vectors(ai: list[list[float]], human: list[list[float]]) -> dict:
    """The direction that separates human texts from AI texts: the average step
    from an AI text to its human version, scaled to unit length. It points
    toward human, so a higher projection means more human sounding.

    `held_out` holds each pair's (AI, human) projections onto the axis learned
    from every other pair. Projecting a pair onto an axis it helped learn would
    overstate how well the category separates, and the score's scale is set by
    these held-out projections. The axis is a mean of differences, so each
    held-out axis is the total minus one pair's step."""
    steps = [[h - a for h, a in zip(hv, av)] for hv, av in zip(human, ai)]
    total = [sum(column) for column in zip(*steps)]
    held_out = []
    for av, hv, step in zip(ai, human, steps):
        axis = unit_of([t - s for t, s in zip(total, step)])
        held_out.append([dot(av, axis), dot(hv, axis)])
    return {"unit": unit_of(total), "held_out": held_out}


def medians(direction: dict) -> tuple[float, float]:
    """The held-out (AI, human) median projections, in raw projection units."""
    held_out = direction["held_out"]
    return median(p[0] for p in held_out), median(p[1] for p in held_out)


def check(direction: dict) -> dict:
    """How well the category tells the person's writing from AI writing, on
    held-out projections. It can't if the human median isn't above the AI
    median, or if most pairs come out with the AI draft above its rewrite.

    0 on the score scale is the midpoint of the two medians, so the shares
    above and below 0 are counted against it. The AUC is the chance that a
    random held-out human text projects above a random held-out AI draft."""
    ai_median, human_median = medians(direction)
    midpoint = (ai_median + human_median) / 2
    ai = [a for a, _ in direction["held_out"]]
    human = [h for _, h in direction["held_out"]]
    ordered = sum(h > a for a, h in zip(ai, human))
    wins = sum((h > a) + 0.5 * (h == a) for h in human for a in ai)
    if human_median <= ai_median:
        problem = "Its held-out human median is not above its AI median."
    elif ordered * 2 <= len(ai):
        problem = "Most of its pairs are misordered when held out."
    else:
        problem = None
    return {
        "pairs": len(ai),
        "ordered": ordered,
        "human_above_zero": sum(h > midpoint for h in human) / len(human),
        "ai_below_zero": sum(a < midpoint for a in ai) / len(ai),
        "auc": wins / (len(human) * len(ai)),
        "ok": problem is None,
        "problem": problem,
    }


def project_score(vector: list[float], direction: dict) -> float:
    """A text's score: its projection onto the axis, rescaled so -1 is the
    category's median AI text and +1 its median human text. Scores can go
    past either end."""
    ai_median, human_median = medians(direction)
    half_gap = (human_median - ai_median) / 2
    if half_gap <= 0:
        raise DirectionError(
            "This category can't tell your writing from AI writing yet. "
            "Run litmus check for details."
        )
    return (dot(vector, direction["unit"]) - (ai_median + human_median) / 2) / half_gap


def same_text(first: str, second: str) -> bool:
    """Two texts that differ only in surrounding whitespace are the same text.
    A pair whose versions are the same adds nothing to the direction."""
    return first.strip() == second.strip()


def score_text(text: str, direction: dict, api_key: str) -> float:
    """A text's score from its whole-text embedding. docs/sentence-scoring.md
    shows why the whole text beats sentence averages."""
    return project_score(embed([text], api_key)[0], direction)
