"""The litmus command: read the example library, check it, and score text."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import library, scoring

# Exit codes. argparse already exits 2 on a usage error.
OK = 0
USER_ERROR = 1  # bad input, a library problem, too few pairs, a failed check
SERVICE_ERROR = 3  # no API key, or the embedding service failed

EPILOG = """exit codes: 0 ok, 1 bad input, library problem or a failed check,
2 usage error, 3 embedding service failed or no API key"""


def count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def read_text(text: str | None, path: str | None, label: str) -> str | None:
    """A text given inline or as a file path; None when neither was given."""
    if path is None:
        return text
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise library.LibraryError(
            f"Can't read the {label} file: {exc.strerror}."
        ) from None


def read_score_input(args: argparse.Namespace) -> str:
    text = read_text(args.text, args.file, "text")
    if text is not None:
        return text
    if sys.stdin.isatty():
        raise library.LibraryError("Give a text, --file PATH, or pipe text in.")
    return sys.stdin.read()


# --- Commands ----------------------------------------------------------------
# Each returns (data for --json, the text a person reads, the exit code).


def category_list(args):
    rows = []
    for category in library.categories().values():
        sources = [e.source for e in category.examples]
        rows.append({
            "name": category.name,
            "examples": len(category.examples),
            "edited": sources.count("edited"),
            "generated": sources.count("generated"),
            "roots": category.roots,
        })
    if not rows:
        return rows, "No categories yet. Make a folder in a root, or use litmus add.", OK
    width = max(len(r["name"]) for r in rows)
    lines = [
        f"{r['name']:<{width}}  {count(r['examples'], 'example')}, with an AI version: "
        f"{r['edited']} edited, {r['generated']} generated  ({', '.join(r['roots'])})"
        for r in rows
    ]
    return rows, "\n".join(lines), OK


def example_markdown(example: library.Example) -> str:
    heading = f"## {example.slug} ({example.date}" + (f", to {example.to})" if example.to else ")")
    parts = [heading]
    if example.context:
        parts += ["### Context", example.context]
    if example.ai:
        parts += [f"### AI version ({example.source})", example.ai]
    parts += ["### Your version" if example.ai else "### Your text", example.text]
    return "\n\n".join(parts)


# How many examples `examples` prints by default: enough to show the voice, few
# enough that a model isn't swamped. Temporary until a test settles it.
EXAMPLES_LIMIT = 10


def examples(args):
    category = library.categories(args.category)[args.category]
    every = library.ordered(category.examples, args.to)
    rows = every[: args.limit]
    title = f"# {args.category}: {count(len(rows), 'example')}" + (
        f" of {len(every)}" if len(rows) < len(every) else ""
    )
    return [asdict(e) for e in rows], "\n\n".join([title] + [example_markdown(e) for e in rows]), OK


def add(args):
    example = library.add(
        args.category,
        args.root,
        args.slug,
        read_text(args.text, args.text_file, "text"),
        args.date,
        args.to,
        read_text(args.context, args.context_file, "context"),
        read_text(args.ai, args.ai_file, "AI version"),
        args.source,
    )
    where = Path(example.root) / example.category / example.slug
    line = f"Added {where}.md" + (f" and {where}{library.AI_SUFFIX}." if example.ai else ".")
    return asdict(example), line, OK


def separation_lines(name: str, result: dict) -> list[str]:
    verdict = (
        f"OK: {name} can tell your writing from AI writing."
        if result["ok"]
        else f"PROBLEM: {result['problem']} Add or fix examples in {name}."
    )
    return [
        f"{name}, {result['pairs_from']} pairs:",
        f"  Held-out pairs ordered correctly: {result['ordered']} of {result['pairs']}",
        f"  Held-out texts of yours scoring above 0: {result['human_above_zero']:.0%}",
        f"  Held-out AI versions scoring below 0: {result['ai_below_zero']:.0%}",
        f"  A text of yours outscores an AI version {result['auc']:.0%} of the time.",
        f"  {verdict}",
    ]


def check(args):
    """Check the files, then each category's separation. The first needs no
    API, so its result is reported even when the second can't run."""
    found, problems = library.load(args.category)
    data = {"problems": problems, "categories": [], "error": None}
    lines = [f"{p['path']}: {p['problem']}" for p in problems]
    lines.append(f"Files: {count(len(problems), 'problem')}.")
    code = USER_ERROR if problems else OK
    try:
        for category in found.values():
            results = library.separation(category)
            data["categories"].append({"category": category.name, "separation": results})
            if not results:
                lines.append(f"{category.name}: too few pairs to check separation.")
            for result in results:
                lines += separation_lines(category.name, result)
                if not result["ok"]:
                    code = USER_ERROR
    except scoring.EmbeddingError as exc:
        data["error"] = str(exc)
        lines.append(f"Separation not checked: {exc}")
        code = SERVICE_ERROR
    return data, "\n".join(lines), code


def score(args):
    result = library.score(args.category, read_score_input(args))
    return result, f"{result['score']:+.2f}  {args.category}", OK


# --- Parser ------------------------------------------------------------------


def text_option(parser: argparse.ArgumentParser, name: str, what: str, required: bool) -> None:
    """--NAME TEXT or --NAME-file PATH: a text inline, or from a file."""
    group = parser.add_mutually_exclusive_group(required=required)
    group.add_argument(f"--{name}", metavar="TEXT", help=what)
    group.add_argument(f"--{name}-file", metavar="PATH", help="the same, read from a file")


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print JSON")

    parser = argparse.ArgumentParser(
        prog="litmus",
        description="Read examples of your writing per voice category, and score whether "
        f"a text sounds like you or like an AI. The library is the folders in {library.ROOTS_VAR}.",
        epilog=EPILOG,
    )
    commands = parser.add_subparsers(dest="command", required=True)

    category = commands.add_parser("category", help="list categories")
    category_cmds = category.add_subparsers(dest="action", required=True)
    p = category_cmds.add_parser(
        "list", parents=[common], help="categories, their example counts and roots"
    )
    p.set_defaults(run=category_list)

    p = commands.add_parser(
        "examples", parents=[common], help="print a category's examples, for an agent to read"
    )
    p.add_argument("category")
    p.add_argument("--to", metavar="NAME", help="put the examples written to NAME first")
    p.add_argument(
        "--limit", type=int, default=EXAMPLES_LIMIT, metavar="N",
        help=f"print at most N examples (default {EXAMPLES_LIMIT})",
    )
    p.set_defaults(run=examples)

    p = commands.add_parser("add", parents=[common], help="write a new example")
    p.add_argument("category")
    p.add_argument("--root", required=True, help=f"the root to write to, one of {library.ROOTS_VAR}")
    p.add_argument("--slug", required=True, help="the file name, like reply-to-sam")
    text_option(p, "text", "your text", required=True)
    text_option(p, "ai", "an AI version of the same message", required=False)
    p.add_argument("--source", choices=library.SOURCES, help="where the AI version came from")
    p.add_argument("--date", metavar="YYYY-MM-DD", help="when you wrote it (default: today)")
    p.add_argument("--to", metavar="NAME", help="who it was for")
    text_option(p, "context", "what an agent would need to write the text", required=False)
    p.set_defaults(run=add)

    p = commands.add_parser(
        "check", parents=[common], help="check the files, and that categories tell you from AI"
    )
    p.add_argument("category", nargs="?")
    p.set_defaults(run=check)

    p = commands.add_parser(
        "score",
        parents=[common],
        help="score a text against a category",
        description="Score a text against a category. Give the text as an "
        "argument or with --file, or pipe it in on stdin.",
        epilog=EPILOG,
    )
    p.add_argument("category")
    source = p.add_mutually_exclusive_group()
    source.add_argument("text", nargs="?")
    source.add_argument("--file", metavar="PATH", help="read the text from a file")
    p.set_defaults(run=score)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        data, text, code = args.run(args)
    except (library.LibraryError, scoring.DirectionError) as exc:
        print(f"litmus: {exc}", file=sys.stderr)
        return USER_ERROR
    except scoring.EmbeddingError as exc:
        print(f"litmus: {exc}", file=sys.stderr)
        return SERVICE_ERROR
    print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else text)
    return code


if __name__ == "__main__":
    sys.exit(main())
