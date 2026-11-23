import json
from datetime import date

from app import cli, library, scoring


def write(folder, slug, text, ai=None, source="edited", **meta):
    """An example written by hand, the way a person would."""
    folder.mkdir(parents=True, exist_ok=True)
    meta = {"date": "2026-11-01", **meta}
    head = "".join(f"{key}: {value}\n" for key, value in meta.items() if value is not None)
    (folder / f"{slug}.md").write_text(f"---\n{head}---\n{text}\n")
    if ai is not None:
        (folder / f"{slug}.ai.md").write_text(f"---\nsource: {source}\n---\n{ai}\n")


def write_pairs(folder, n, start=0, source="edited"):
    for i in range(start, start + n):
        write(folder, f"{source}-{i}", f"plain {i}", ai=f"AI draft {i} that delves", source=source)


def problems(run):
    code, out, _ = run("check", "--json")
    return code, [(p["path"].rsplit("/", 1)[-1], p["problem"]) for p in json.loads(out)["problems"]]


# --- Roots -------------------------------------------------------------------


def test_library_must_be_set(run, monkeypatch, tmp_path):
    monkeypatch.delenv(library.ROOTS_VAR)
    code, _, err = run("category", "list")
    assert code == cli.USER_ERROR and library.ROOTS_VAR in err
    monkeypatch.setenv(library.ROOTS_VAR, str(tmp_path / "missing"))
    code, _, err = run("category", "list")
    assert code == cli.USER_ERROR and "not a folder" in err


def test_roots_merge_categories_of_the_same_name(run, root, tmp_path, monkeypatch):
    work = tmp_path / "work"
    write(root / "chat", "one", "mine", ai="AI one", to="sam")
    write(work / "chat", "two", "mine too")
    write(work / "slack", "three", "hi")
    (root / "README.md").write_text("Not an example.")
    (root / ".git").mkdir()
    monkeypatch.setenv(library.ROOTS_VAR, f"{root}:{work}")

    code, out, _ = run("category", "list", "--json")
    assert code == cli.OK
    assert json.loads(out) == [
        {"name": "chat", "examples": 2, "edited": 1, "generated": 0,
         "roots": [str(root.resolve()), str(work.resolve())]},
        {"name": "slack", "examples": 1, "edited": 0, "generated": 0,
         "roots": [str(work.resolve())]},
    ]
    assert run("category", "list")[1].startswith("chat   2 examples, with an AI version: 1 edited")


# --- Reading and checking files ----------------------------------------------


def test_a_valid_library_has_no_problems(run, root):
    write(root / "chat", "one", "mine", ai="AI one", to="sam", context="A reply.")
    code, out, _ = run("check")
    assert code == cli.OK and out.startswith("Files: 0 problems.")


def test_file_problems_are_reported_with_their_paths(run, root):
    chat = root / "chat"
    write(chat, "no-date", "text", date=None)
    write(chat, "bad-date", "text", date="2026-02-30")
    write(chat, "loose-date", "text", date="2026-2-3")
    write(chat, "unknown-key", "text", mood="happy")
    write(chat, "same", "Same text", ai="  Same text  ")
    write(chat, "empty", "  ")
    write(chat, "no-source", "mine")
    (chat / "no-source.ai.md").write_text("---\n---\nAI\n")
    write(chat, "bad-source", "mine", ai="AI", source="invented")
    (chat / "orphan.ai.md").write_text("---\nsource: edited\n---\nAI\n")
    (chat / "no-frontmatter.md").write_text("Just text.\n")
    (chat / "unclosed.md").write_text("---\ndate: 2026-11-01\nText.\n")
    write(chat, "Bad Slug", "text")
    (root / "Bad Category").mkdir()

    code, found = problems(run)
    assert code == cli.USER_ERROR
    by_file = dict(found)
    assert by_file["no-date.md"] == "It has no date."
    assert "YYYY-MM-DD" in by_file["bad-date.md"] and "YYYY-MM-DD" in by_file["loose-date.md"]
    assert by_file["unknown-key.md"].startswith("Unknown frontmatter key: mood.")
    assert by_file["same.ai.md"] == "The AI version is the same as the text."
    assert by_file["empty.md"] == "The text is empty."
    assert by_file["no-source.ai.md"].startswith("It has no source.")
    assert "invented" in by_file["bad-source.ai.md"]
    assert by_file["orphan.ai.md"] == "There is no orphan.md for it to go with."
    assert "--- line" in by_file["no-frontmatter.md"] and "closing" in by_file["unclosed.md"]
    assert "slug" in by_file["Bad Slug.md"] and "category name" in by_file["Bad Category"]
    assert len(found) == 13


def test_validation_needs_no_api(run, root, monkeypatch, tmp_path):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setattr(scoring, "REPO_ROOT", tmp_path)  # no .env there
    write(root / "chat", "no-date", "text", date=None)
    code, out, _ = run("check", "chat")
    assert code == cli.USER_ERROR and "no-date.md: It has no date." in out

    write_pairs(root / "slack", 2)
    code, out, _ = run("check", "--json")
    result = json.loads(out)
    assert code == cli.SERVICE_ERROR and len(result["problems"]) == 1
    assert "OPENROUTER_API_KEY" in result["error"]


def test_other_commands_refuse_a_library_with_problems(run, root):
    write(root / "chat", "no-date", "text", date=None)
    code, _, err = run("examples", "chat")
    assert code == cli.USER_ERROR and "no-date.md: It has no date." in err and "litmus check" in err


# --- examples ----------------------------------------------------------------


def test_examples_are_newest_first(run, root):
    chat = root / "chat"
    write(chat, "old", "old text", date="2026-01-01", to="ana")
    write(chat, "new", "new text", ai="AI new", date="2026-11-01", context="Reply to Sam.")
    write(chat, "mid", "mid text", date="2026-06-01", to="Sam")

    code, out, _ = run("examples", "chat", "--json")
    assert code == cli.OK and [e["slug"] for e in json.loads(out)] == ["new", "mid", "old"]
    assert list(json.loads(out)[0]) == [
        "category", "slug", "root", "date", "to", "context", "text", "ai", "source",
    ]

    text = run("examples", "chat")[1]
    assert text.startswith("# chat: 3 examples\n\n## new (2026-11-01)\n\n### Context\n\nReply to Sam.")
    assert "### AI version (edited)\n\nAI new\n\n### Your version\n\nnew text" in text
    assert "## mid (2026-06-01, to Sam)" in text


def test_examples_to_a_person_come_first(run, root):
    chat = root / "chat"
    write(chat, "old", "old text", date="2026-01-01", to="ana")
    write(chat, "new", "new text", date="2026-11-01")
    write(chat, "mid", "mid text", date="2026-06-01", to="Ana")
    write(chat, "other", "other text", date="2026-12-01", to="sam")
    code, out, _ = run("examples", "chat", "--to", "ana", "--json")
    assert [e["slug"] for e in json.loads(out)] == ["mid", "old", "other", "new"]


def test_examples_stop_at_the_limit(run, root):
    chat = root / "chat"
    for day in range(1, 13):
        write(chat, f"day-{day}", f"text {day}", date=f"2026-11-{day:02d}", to="ana" if day < 3 else None)
    code, out, _ = run("examples", "chat", "--to", "ana", "--json")
    assert [e["slug"] for e in json.loads(out)] == ["day-2", "day-1"] + [f"day-{d}" for d in range(12, 4, -1)]
    assert run("examples", "chat")[1].startswith("# chat: 10 examples of 12")
    assert len(json.loads(run("examples", "chat", "--limit", "3", "--json")[1])) == 3


def test_examples_of_an_unknown_category(run, root):
    assert run("examples", "chat")[0] == cli.USER_ERROR
    assert run("examples", "Chat")[0] == cli.USER_ERROR


# --- add ---------------------------------------------------------------------


def test_add_writes_files_that_read_back(run, root, tmp_path):
    context = "Reply to Sam, who asked: does it batch?\n  Indented line.\n\n# not a heading"
    context_file = tmp_path / "context.md"
    context_file.write_text(context + "\n")
    code, out, _ = run(
        "add", "chat", "--root", str(root), "--slug", "reply-to-sam",
        "--text", "Yes: it batches.", "--ai", "Great question! It does batch.", "--source", "edited",
        "--date", "2026-03-09", "--to", "yes: Sam", "--context-file", str(context_file), "--json",
    )
    assert code == cli.OK
    added = json.loads(out)
    assert (root / "chat" / "reply-to-sam.md").read_text().startswith(
        "---\ndate: 2026-03-09\nto: 'yes: Sam'\ncontext: |\n  Reply to Sam"
    )
    assert (root / "chat" / "reply-to-sam.ai.md").read_text() == (
        "---\nsource: edited\n---\nGreat question! It does batch.\n"
    )
    read_back = json.loads(run("examples", "chat", "--json")[1])
    assert read_back == [added]
    assert added["context"] == context and added["to"] == "yes: Sam"
    assert run("check")[0] == cli.OK


def test_add_defaults_to_today_without_an_ai_version(run, root):
    code, out, _ = run("add", "slack", "--root", str(root), "--slug", "hi", "--text", "hi", "--json")
    added = json.loads(out)
    assert code == cli.OK and added["date"] == date.today().isoformat()
    assert added["ai"] is None and not (root / "slack" / "hi.ai.md").exists()
    assert (root / "slack" / "hi.md").read_text() == f"---\ndate: {date.today()}\n---\nhi\n"


def test_add_needs_a_root_from_the_library(run, root, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    code, _, err = run("add", "chat", "--root", str(other), "--slug", "a", "--text", "a")
    assert code == cli.USER_ERROR and "not one of the roots" in err
    assert run("add", "chat", "--slug", "a", "--text", "a")[0] == 2  # --root is required


def test_add_refuses_to_overwrite(run, root):
    write(root / "chat", "taken", "mine")
    code, _, err = run("add", "chat", "--root", str(root), "--slug", "taken", "--text", "new")
    assert code == cli.USER_ERROR and "already exists" in err
    assert (root / "chat" / "taken.md").read_text().endswith("mine\n")
    (root / "chat" / "orphan.ai.md").write_text("---\nsource: edited\n---\nAI\n")
    assert run("add", "chat", "--root", str(root), "--slug", "orphan", "--text", "x")[0] == cli.USER_ERROR


def test_add_needs_a_source_exactly_with_an_ai_version(run, root):
    base = ("add", "chat", "--root", str(root), "--slug", "a", "--text", "mine")
    code, _, err = run(*base, "--ai", "AI")
    assert code == cli.USER_ERROR and "source" in err
    assert run(*base, "--source", "edited")[0] == cli.USER_ERROR
    assert run(*base, "--ai", "AI", "--source", "invented")[0] == 2
    assert not (root / "chat").exists()
    assert run(*base, "--ai", "AI", "--source", "generated")[0] == cli.OK


def test_add_checks_its_input(run, root):
    base = ("add", "chat", "--root", str(root))
    assert run(*base, "--slug", "a", "--text", "same", "--ai", " same ", "--source", "edited")[0] == 1
    assert run(*base, "--slug", "a", "--text", "  ")[0] == cli.USER_ERROR
    assert run(*base, "--slug", "A b", "--text", "x")[0] == cli.USER_ERROR
    assert run(*base, "--slug", "a", "--text", "x", "--date", "2026-13-01")[0] == cli.USER_ERROR
    assert not (root / "chat").exists()


# --- Scoring -----------------------------------------------------------------


def test_score_needs_two_pairs(run, root, fake_embed):
    write_pairs(root / "slack", 1)
    write(root / "slack", "no-ai", "plain")
    code, _, err = run("score", "slack", "hello")
    assert code == cli.USER_ERROR and "at least 2" in err
    assert fake_embed.calls == []


def test_score_learns_from_the_pairs_and_caches_embeddings(run, root, fake_embed, tmp_path):
    write_pairs(root / "slack", 3)
    write(root / "slack", "no-ai", "plain AI words")  # no AI version, so not learned from

    code, out, _ = run("score", "slack", "plain words", "--json")
    # The fake puts every AI text at -1 and every human text at 0 on the axis.
    assert code == cli.OK and json.loads(out) == {"category": "slack", "score": 1.0}
    assert len(fake_embed.calls) == 2 and len(fake_embed.calls[0]) == 6

    ai_file = tmp_path / "draft.txt"
    ai_file.write_text("AI wrote this")
    code, out, _ = run("score", "slack", "--file", str(ai_file))
    assert code == cli.OK and out.strip() == "-1.00  slack"
    assert fake_embed.calls[2:] == [["AI wrote this"]]  # the library came from the cache

    write(root / "slack", "edited-0", "plain 0, edited", ai="AI draft 0 that delves")
    run("score", "slack", "plain words")
    assert fake_embed.calls[3:] == [["plain 0, edited"], ["plain words"]]


def test_metadata_is_not_scored(run, root, fake_embed):
    write_pairs(root / "slack", 2)
    first = run("score", "slack", "plain words", "--json")[1]
    calls = len(fake_embed.calls)
    write(root / "slack", "edited-0", "plain 0", ai="AI draft 0 that delves",
          date="2020-01-01", context="AI AI AI", to="AI")
    assert run("score", "slack", "plain words", "--json")[1] == first
    assert len(fake_embed.calls) == calls + 1  # only the scored text


def test_score_reads_stdin(run, root, fake_embed, monkeypatch):
    write_pairs(root / "slack", 2)
    monkeypatch.setattr("sys.stdin", _Stdin("plain words\n"))
    code, out, _ = run("score", "slack", "--json")
    assert code == cli.OK and json.loads(out)["category"] == "slack"


def test_score_takes_one_text_source(run, tmp_path):
    path = tmp_path / "t.txt"
    path.write_text("x")
    assert run("score", "slack", "inline", "--file", str(path))[0] == 2


def test_missing_api_key_is_a_service_error(run, root, fake_embed, monkeypatch, tmp_path):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setattr(scoring, "REPO_ROOT", tmp_path)  # no .env there
    write_pairs(root / "slack", 2)
    code, _, err = run("score", "slack", "hello")
    assert code == cli.SERVICE_ERROR and "OPENROUTER_API_KEY" in err


class _Stdin:
    def __init__(self, text):
        self.text = text

    def isatty(self):
        return False

    def read(self):
        return self.text


# --- Scale and check ---------------------------------------------------------


def test_held_out_projections_use_the_other_pairs_only():
    # Pairs 1 and 2 step along y; pair 0 steps along x. Held out, pair 0 is
    # projected onto y alone, so its own step can't flatter it.
    ai = [[0.0, 0.0], [0.0, 1.0], [0.0, 2.0]]
    human = [[3.0, 0.0], [0.0, 2.0], [0.0, 3.0]]
    learned = scoring.direction_from_vectors(ai, human)
    assert learned["held_out"][0] == [0.0, 0.0]
    y = 1 / 10**0.5  # the axis without pair 1 is (3, 1), normalised
    assert learned["held_out"][1] == [y * 1.0, y * 2.0]
    assert learned["unit"] == [3 / 13**0.5, 2 / 13**0.5]


def test_scale_puts_the_medians_at_minus_and_plus_one():
    learned = {"unit": [1.0, 0.0], "held_out": [[0.1, 0.5], [0.2, 0.6], [0.3, 0.4]]}
    assert scoring.medians(learned) == (0.2, 0.5)
    assert abs(scoring.project_score([0.2, 9.0], learned) + 1) < 1e-12
    assert abs(scoring.project_score([0.5, 9.0], learned) - 1) < 1e-12
    assert abs(scoring.project_score([0.8, 9.0], learned) - 3) < 1e-12  # past +1 is fine


def test_check_reports_held_out_separation():
    # AI median 0.3, human median 0.5, so 0 on the score scale is 0.4.
    learned = {"unit": [1.0], "held_out": [[0.1, 0.5], [0.45, 0.6], [0.3, 0.2]]}
    result = scoring.check(learned)
    assert result["ok"] and result["ordered"] == 2 and result["pairs"] == 3
    assert result["human_above_zero"] == 2 / 3 and result["ai_below_zero"] == 2 / 3
    assert result["auc"] == 7 / 9  # 7 of the 9 human-vs-AI comparisons go the right way
    assert "ai_median" not in result


def test_check_flags_a_category_that_cannot_separate():
    misordered = {"unit": [1.0], "held_out": [[0.5, 0.4], [0.5, 0.6], [0.3, 0.2]]}
    result = scoring.check(misordered)
    assert not result["ok"] and result["ordered"] == 1 and "median" in result["problem"]

    mostly_wrong = {"unit": [1.0], "held_out": [[0.0, 1.0], [0.5, 0.4], [0.6, 0.5], [0.0, 2.0]]}
    result = scoring.check(mostly_wrong)
    assert not result["ok"] and "misordered" in result["problem"]

    try:
        scoring.project_score([1.0], misordered)
    except scoring.DirectionError:
        pass
    else:
        raise AssertionError("an inverted scale must not score")


def test_check_reports_separation_per_source(run, root, fake_embed):
    write_pairs(root / "slack", 1)
    code, out, _ = run("check", "slack")
    assert code == cli.OK and "slack: too few pairs to check separation." in out

    write_pairs(root / "slack", 2, start=1)
    code, out, _ = run("check", "slack")
    assert code == cli.OK
    assert "slack, edited pairs:" in out and "ordered correctly: 3 of 3" in out
    assert "outscores an AI version 100% of the time" in out
    assert out.strip().endswith("OK: slack can tell your writing from AI writing.")

    write_pairs(root / "slack", 2, source="generated")
    result = json.loads(run("check", "--json")[1])
    separation = result["categories"][0]["separation"]
    assert [(s["pairs_from"], s["pairs"]) for s in separation] == [
        ("edited", 3), ("generated", 2), ("all", 5),
    ]
    assert all(s["ok"] and s["auc"] == 1.0 for s in separation)


def test_failed_separation_exits_1(run, root, monkeypatch):
    write_pairs(root / "slack", 2)
    failing = {
        "pairs_from": "edited", "pairs": 4, "ordered": 1, "human_above_zero": 0.25,
        "ai_below_zero": 0.5, "auc": 0.3, "ok": False,
        "problem": "Most of its pairs are misordered when held out.",
    }
    monkeypatch.setattr(library, "separation", lambda category: [failing])
    code, out, _ = run("check", "slack")
    assert code == cli.USER_ERROR and "PROBLEM: Most of its pairs" in out
