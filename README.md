# Litmus

Litmus is a command-line tool that keeps examples of your writing and tells you whether a text sounds like you or like an AI wrote it. An agent can read your examples before it drafts something in your voice, and you can score a draft before you send it.

You write differently in different places, so Litmus keeps a separate voice category for each one, such as `chat` for messages to an agent, `docs` or `slack`. Each example is a text you wrote, optionally with an AI version of the same message. A category learns from its examples that have an AI version. You then score a new text against one category. A score of -1 means it reads like a typical AI version in that category, and +1 like a typical text of yours.

```
$ litmus score chat --file notes.md
+0.42  chat
```

## Setup

Litmus embeds texts with OpenAI's `text-embedding-3-small`, called through OpenRouter, so scoring needs an OpenRouter API key. Reading and adding examples don't.

```bash
git clone <repo-url> litmus
cd litmus
echo "OPENROUTER_API_KEY=sk-or-..." > .env
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
```

The key can also come from the `OPENROUTER_API_KEY` environment variable.

To get the `litmus` command, link `bin/litmus` into a folder on your PATH:

```bash
ln -s "$PWD/bin/litmus" ~/.local/bin/litmus
```

The script finds the repo from its own location and runs the CLI with the repo's `.venv`.

Then tell Litmus where your examples are. `LITMUS_LIBRARY` holds one or more folders, separated by `:`. Litmus has no default, and stops with an error if it isn't set.

```bash
export LITMUS_LIBRARY=~/notes/voice:~/work/notes/voice
```

## Why examples are files

Your examples are plain markdown files in folders you already keep, so they are backed up with your notes, you can read and edit them by hand, and personal and work examples can live in different folders. Litmus only reads those folders. To rename a category, rename its folder; to delete an example, delete its files.

## The file format

Each root folder holds one folder per category. A category name uses lowercase letters, digits and hyphens. Files at the root itself, like a README, are ignored, and so are hidden folders. Categories with the same name in several roots are one category.

```
<root>/<category>/<slug>.md       your text (required)
<root>/<category>/<slug>.ai.md    the AI version of the same message (optional)
```

A slug follows the same rule as a category name, like `reply-to-sam`.

`<slug>.md` holds your text, after its frontmatter:

```
---
date: 2026-11-23
to: sam
context: |
  Reply to Sam, who asked in #eng whether the API supports batching.
  It does, since last week's release.
---
Yes, since last week. Pass a list instead of one item.
```

- `date` is required: when you wrote it, as YYYY-MM-DD.
- `to` is optional: who it was for, a person's name or a group like `team`.
- `context` is optional: what an agent would need to know to write the text, such as who it's to, what they asked, and the situation.

`<slug>.ai.md` holds the AI version:

```
---
source: edited
---
Great question! The API does support batching as of the latest release ...
```

- `source` is required. `edited` means it is an agent's draft that you rewrote into your text. `generated` means it was written later, from the context.

The frontmatter is the block between a first line of `---` and the next `---` line, and the text is everything after it. Litmus strips whitespace from the start and end of every text. A file is wrong, and `litmus check` says why, if it has a key not listed here, a missing or badly written date, an empty text, an AI version whose text is the same as yours, or an `.ai.md` without its `.md`.

None of the frontmatter is scored.

## Commands

```bash
litmus category list                     # categories, their example counts, and their roots
litmus examples CATEGORY                 # the 10 newest examples, as one markdown document
litmus examples CATEGORY --to NAME       # the examples written to NAME first
litmus add CATEGORY --root DIR --slug SLUG --text TEXT
    --ai TEXT --source edited|generated  # optional; the source is needed exactly when the AI version is
    --date YYYY-MM-DD --to NAME --context TEXT    # optional. The date defaults to today
litmus check                             # every file, and every category's separation
litmus check CATEGORY
litmus score CATEGORY "Some text to check."
litmus score CATEGORY --file post.md
pbpaste | litmus score CATEGORY
```

`--text`, `--ai` and `--context` each have a `-file` version, like `--text-file mine.md`.

`examples` is for an agent to read before it writes in your voice. Each example shows its slug, date and who it was for, then its context, its AI version, and your version, so each pair reads as a before and after. Examples are newest first, and with `--to`, the ones written to that person come before the rest. It prints the first 10; `--limit N` changes that. It needs no API key and works offline.

`add` writes the files for you. `--root` must be one of the roots in `LITMUS_LIBRARY`, and Litmus never guesses which. It makes the category folder if needed, and refuses to overwrite a slug that exists.

`examples`, `category list` and `score` refuse to run while the library has a wrong file. `check` lists every one with its path.

Every command takes `--json`, for scripts and agents. A score in JSON looks like this:

```json
{
  "category": "chat",
  "score": 0.42
}
```

Errors go to stderr, and the exit code tells you what went wrong:

| Code | Meaning |
| --- | --- |
| 0 | Success, whatever the score. |
| 1 | Bad input or library state, such as an unknown category, a wrong file, `LITMUS_LIBRARY` not set, or fewer than 2 examples with an AI version. Also a `check` that finds a problem. |
| 2 | The command was used wrongly, such as a missing argument. |
| 3 | No API key, or the embedding service failed. |

## How scoring works

Litmus turns each text into an embedding: a list of numbers that places the text in a space where similar texts sit close together. For each category:

1. It embeds your text and the AI version of every example that has one. Such an example is a pair.
2. It averages the step from each AI version to your text. This gives a direction that points from AI writing towards yours. How far a text sits along this direction is its projection.
3. It also projects each pair onto the direction learned from all the other pairs. This held-out projection shows how the category does on a text it hasn't learned from. Projecting a pair onto a direction it helped learn would make the category look better than it is.
4. A new text's score is its projection, rescaled so that -1 is the median held-out AI version and +1 the median held-out text of yours. Scores can go past either end.

Each category sets its scale from its own pairs, so a score of +0.5 means about the same thing in every category. But a text that scores well against `slack` can still score badly against `chat`.

Litmus caches every embedding of an example in `~/.cache/litmus/embeddings.json`, or under `$XDG_CACHE_HOME` when it is set, keyed by the model and the text. Editing one file re-embeds only that text, and scoring a text against an unchanged category costs one embedding call.

Litmus scores the whole text at once. Splitting it into sentences and combining their scores separates the two kinds of writing less well, as [docs/sentence-scoring.md](docs/sentence-scoring.md) shows. [docs/local-embeddings.md](docs/local-embeddings.md) explains why Litmus uses an API model instead of a local one.

## Checking the library

```
$ litmus check chat
Files: 0 problems.
chat, edited pairs:
  Held-out pairs ordered correctly: 26 of 26
  Held-out texts of yours scoring above 0: 85%
  Held-out AI versions scoring below 0: 81%
  A text of yours outscores an AI version 93% of the time.
  OK: chat can tell your writing from AI writing.
```

`check` first checks every file, which needs no API key. Then, for each category with at least 2 pairs, it checks whether the category can tell your writing apart from AI writing. Run it after you add examples, and before you trust a category's scores.

A category with both kinds of AI version is checked three times: on its `edited` pairs, on its `generated` pairs, and on all of them. Scores use all of them.

Every number comes from the held-out projections, so it shows how the category does on texts it hasn't learned from.

- A pair is ordered correctly when your text scores above its AI version.
- The two shares say how often a text lands on the right side of 0.
- The last number compares every text of yours with every AI version, across pairs. With `--json` it is called `auc`.

The check reports a problem, and exits with 1, if a file is wrong, if the median text of yours doesn't score above the median AI version, or if most pairs are in the wrong order. Litmus refuses to score against a category whose median text of yours doesn't score above its median AI version. If the embedding service fails, the file check is still reported, and the exit code is 3.

With `--json`, the check gives:

```json
{
  "problems": [],
  "categories": [
    {
      "category": "chat",
      "separation": [
        {
          "pairs_from": "edited",
          "pairs": 26,
          "ordered": 26,
          "human_above_zero": 0.846,
          "ai_below_zero": 0.808,
          "auc": 0.928,
          "ok": true,
          "problem": null
        }
      ]
    }
  ],
  "error": null
}
```

Each problem has a `path` and a `problem`.

## Development

```bash
cd backend && ../.venv/bin/python -m pytest
```

The tests use a fake embedder, so they make no API calls.
