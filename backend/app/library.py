"""The library: voice categories of examples, kept as markdown files.

LITMUS_LIBRARY names one or more root folders. Each root holds one folder per
category, and each category folder holds the examples:

    <root>/<category>/<slug>.md       the person's text
    <root>/<category>/<slug>.ai.md    an AI version of the same message, optional

Categories with the same name in several roots are one category. The README
documents the frontmatter each file carries.
"""

import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from . import scoring

ROOTS_VAR = "LITMUS_LIBRARY"

# Scoring needs a direction, and a direction needs at least this many pairs.
MIN_PAIRS = 2

# The embedding model tops out at 8192 tokens per input; this sits well under
# that so an over-long text fails here with a clear message.
MAX_TEXT_CHARS = 20_000

NAME_RULE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

TEXT_KEYS = ("date", "to", "context")
AI_KEYS = ("source",)
AI_SUFFIX = ".ai.md"

# edited: an agent's draft the person rewrote. generated: written later, from
# the example's context.
SOURCES = ("edited", "generated")


class LibraryError(ValueError):
    """Something the user can fix: an unknown name, a bad file, too few pairs."""


@dataclass
class Example:
    category: str
    slug: str
    root: str
    date: str
    to: str | None
    context: str | None
    text: str
    ai: str | None = None
    source: str | None = None


@dataclass
class Category:
    name: str
    roots: list[str] = field(default_factory=list)
    examples: list[Example] = field(default_factory=list)


# --- Roots -------------------------------------------------------------------


def roots() -> list[Path]:
    paths = [Path(p).expanduser().resolve() for p in os.environ.get(ROOTS_VAR, "").split(":") if p]
    if not paths:
        raise LibraryError(
            f"Set {ROOTS_VAR} to your library folder, or to several separated by ':'."
        )
    for path in paths:
        if not path.is_dir():
            raise LibraryError(f"{ROOTS_VAR} names {path}, which is not a folder.")
    return paths


# --- Validation --------------------------------------------------------------


def valid_name(name: str, what: str = "category name") -> str:
    if not NAME_RULE.fullmatch(name):
        raise LibraryError(
            f"'{name}' is not a valid {what}. "
            "Use lowercase letters, digits and hyphens, like x-posts."
        )
    return name


def valid_text(text: str, label: str = "text") -> str:
    """The one rule for what counts as a scorable text. Surrounding whitespace
    is dropped, so a file's trailing newline does not change its score."""
    text = text.strip()
    if not text:
        raise LibraryError(f"The {label} is empty.")
    if len(text) > MAX_TEXT_CHARS:
        raise LibraryError(f"The {label} is over {MAX_TEXT_CHARS:,} characters.")
    return text


def valid_ai(ai: str, text: str) -> str:
    ai = valid_text(ai, "AI version")
    if scoring.same_text(ai, text):
        raise LibraryError("The AI version is the same as the text.")
    return ai


def valid_date(text: str) -> str:
    """A calendar date written YYYY-MM-DD."""
    try:
        if date.fromisoformat(text).isoformat() == text:
            return text
    except ValueError:
        pass
    raise LibraryError(f"'{text}' is not a date. Write it as YYYY-MM-DD, like 2026-11-23.")


def valid_source(source: str) -> str:
    if source not in SOURCES:
        raise LibraryError(f"The source '{source}' is not one of: {', '.join(SOURCES)}.")
    return source


def optional_text(text: str | None) -> str | None:
    """Metadata that isn't scored, like an example's context. Empty is none."""
    return (text or "").strip() or None


# --- Reading -----------------------------------------------------------------


def frontmatter(path: Path, allowed: tuple[str, ...]) -> tuple[dict[str, str], str]:
    """A file's frontmatter and its body. The frontmatter is the YAML between
    a first line of --- and the next --- line, and the body is everything
    after. Every value is read as text, so a date stays as it was written."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise LibraryError(f"Can't read it: {exc}.") from None
    if not lines or lines[0] != "---":
        raise LibraryError("It doesn't start with a --- line.")
    if "---" not in lines[1:]:
        raise LibraryError("Its frontmatter has no closing --- line.")
    end = lines.index("---", 1)
    try:
        meta = yaml.load("\n".join(lines[1:end]), Loader=yaml.BaseLoader) or {}
    except yaml.YAMLError as exc:
        problem = getattr(exc, "problem", None) or exc
        raise LibraryError(f"Its frontmatter is not valid YAML: {problem}.") from None
    if not isinstance(meta, dict):
        raise LibraryError("Its frontmatter is not a set of keys.")
    unknown = [key for key in meta if key not in allowed]
    if unknown:
        raise LibraryError(
            f"Unknown frontmatter key: {', '.join(unknown)}. Allowed: {', '.join(allowed)}."
        )
    for key, value in meta.items():
        if not isinstance(value, str):
            raise LibraryError(f"'{key}' must be text.")
    return meta, "\n".join(lines[end + 1 :])


def read_example(category: str, root: Path, path: Path) -> Example:
    slug = valid_name(path.name.removesuffix(".md"), "slug")
    meta, body = frontmatter(path, TEXT_KEYS)
    if "date" not in meta:
        raise LibraryError("It has no date.")
    return Example(
        category=category,
        slug=slug,
        root=str(root),
        date=valid_date(meta["date"]),
        to=optional_text(meta.get("to")),
        context=optional_text(meta.get("context")),
        text=valid_text(body),
    )


def read_ai(path: Path, example: Example) -> None:
    meta, body = frontmatter(path, AI_KEYS)
    if "source" not in meta:
        raise LibraryError(f"It has no source. Give one of: {', '.join(SOURCES)}.")
    example.source = valid_source(meta["source"])
    example.ai = valid_ai(body, example.text)


def read_category(category: str, root: Path, problems: list[dict]) -> list[Example]:
    """The examples in one category folder. A file that breaks a rule is left
    out, and its problem added to problems."""
    folder = root / category
    files = sorted(folder.glob("*.md"))
    examples = {}
    for path in files:
        if path.name.endswith(AI_SUFFIX):
            continue
        try:
            example = read_example(category, root, path)
            examples[example.slug] = example
        except LibraryError as exc:
            problems.append({"path": str(path), "problem": str(exc)})
    for path in files:
        if not path.name.endswith(AI_SUFFIX):
            continue
        slug = path.name.removesuffix(AI_SUFFIX)
        try:
            if not (folder / f"{slug}.md").exists():
                raise LibraryError(f"There is no {slug}.md for it to go with.")
            if slug in examples:  # otherwise its text file's problem is reported
                read_ai(path, examples[slug])
        except LibraryError as exc:
            problems.append({"path": str(path), "problem": str(exc)})
    return list(examples.values())


def load(category: str | None = None) -> tuple[dict[str, Category], list[dict]]:
    """Every category across the roots, or just one, and the problems found
    reading them. A category is a folder in a root; hidden folders and files
    at a root itself are ignored."""
    if category is not None:
        valid_name(category)
    found: dict[str, Category] = {}
    problems: list[dict] = []
    for root in roots():
        for folder in sorted(root.iterdir()):
            if not folder.is_dir() or folder.name.startswith("."):
                continue
            if category is not None and folder.name != category:
                continue
            try:
                valid_name(folder.name)
            except LibraryError as exc:
                problems.append({"path": str(folder), "problem": str(exc)})
                continue
            entry = found.setdefault(folder.name, Category(folder.name))
            entry.roots.append(str(root))
            entry.examples += read_category(folder.name, root, problems)
    if category is not None and category not in found:
        raise LibraryError(f"No category named '{category}'.")
    return dict(sorted(found.items())), problems


def categories(category: str | None = None) -> dict[str, Category]:
    """Like load, but any problem is an error. Only `litmus check` reads a
    library that has problems, so it can report them."""
    found, problems = load(category)
    if problems:
        lines = [f"{p['path']}: {p['problem']}" for p in problems]
        raise LibraryError(
            "The library has problems. Fix them, then run litmus check.\n  " + "\n  ".join(lines)
        )
    return found


def ordered(examples: list[Example], to: str | None = None) -> list[Example]:
    """Newest first, with the examples written to `to` before the rest."""
    newest = sorted(sorted(examples, key=lambda e: e.slug), key=lambda e: e.date, reverse=True)
    if to is not None:
        newest.sort(key=lambda e: (e.to or "").casefold() != to.casefold())
    return newest


# --- Writing -----------------------------------------------------------------


class _Block(str):
    """A string YAML writes as a literal block."""


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(
    _Block, lambda dumper, text: dumper.represent_scalar("tag:yaml.org,2002:str", text, style="|")
)


def file_text(meta: dict, body: str) -> str:
    """A file that frontmatter reads back as meta and body."""
    dumped = yaml.dump(meta, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=float("inf"))
    return f"---\n{dumped}---\n{body}\n"


def add(
    category: str,
    root: str,
    slug: str,
    text: str,
    written: str | None = None,
    to: str | None = None,
    context: str | None = None,
    ai: str | None = None,
    source: str | None = None,
) -> Example:
    """Write a new example, and its AI version when there is one. The date
    defaults to today. An existing slug is never overwritten."""
    valid_name(category)
    valid_name(slug, "slug")
    target = Path(root).expanduser().resolve()
    if target not in roots():
        raise LibraryError(
            f"{target} is not one of the roots in {ROOTS_VAR}: "
            + ", ".join(str(r) for r in roots())
        )
    if (ai is None) != (source is None):
        raise LibraryError("Give a source exactly when you give an AI version.")
    example = Example(
        category=category,
        slug=slug,
        root=str(target),
        date=date.today().isoformat() if written is None else valid_date(written),
        to=optional_text(to),
        context=optional_text(context),
        text=valid_text(text),
    )
    if ai is not None:
        example.ai, example.source = valid_ai(ai, example.text), valid_source(source)

    folder = target / category
    text_path, ai_path = folder / f"{slug}.md", folder / f"{slug}{AI_SUFFIX}"
    for path in (text_path, ai_path):
        if path.exists():
            raise LibraryError(f"{path} already exists.")
    meta = {"date": date.fromisoformat(example.date)}
    if example.to:
        meta["to"] = example.to
    if example.context:
        meta["context"] = _Block(example.context + "\n")
    folder.mkdir(exist_ok=True)
    text_path.write_text(file_text(meta, example.text), encoding="utf-8")
    if example.ai:
        ai_path.write_text(file_text({"source": example.source}, example.ai), encoding="utf-8")
    return example


# --- Scoring -----------------------------------------------------------------


def direction(name: str, examples: list[Example]) -> dict:
    """The direction learned from the examples that have an AI version."""
    pairs = [(e.ai, e.text) for e in examples if e.ai]
    if len(pairs) < MIN_PAIRS:
        raise LibraryError(
            f"'{name}' needs at least {MIN_PAIRS} examples with an AI version to learn from, "
            f"and has {len(pairs)}."
        )
    return scoring.learn_direction(pairs, scoring.load_api_key())


def score(category: str, text: str) -> dict:
    examples = categories(category)[category].examples
    text = valid_text(text)
    learned = direction(category, examples)
    return {
        "category": category,
        "score": scoring.score_text(text, learned, scoring.load_api_key()),
    }


def separation(category: Category) -> list[dict]:
    """How well the category tells the person's text from AI text: for each
    source with enough pairs and, when it has both, for all its pairs."""
    groups = {s: [e for e in category.examples if e.source == s] for s in SOURCES}
    groups = {s: members for s, members in groups.items() if members}
    if len(groups) > 1:
        groups["all"] = [e for e in category.examples if e.ai]
    return [
        {"pairs_from": label, **scoring.check(direction(category.name, members))}
        for label, members in groups.items()
        if len(members) >= MIN_PAIRS
    ]
