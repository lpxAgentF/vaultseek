# vaultseek

Semantic search over a folder of markdown notes, running entirely on your machine.

Ask in plain language and get the passage back, even when you cannot remember the words you
originally wrote. Searching a vault of cooking notes for *"how do I keep my bread starter alive"*
returns the section headed **Starter maintenance**, which contains neither "bread" nor "alive".

No API key. No account. No database. No network call once the model is cached. Your notes are read
from disk and stay there.

---

## Prerequisites

You need all of these before anything below works.

- **Python 3.9 or newer.** Check with `python --version`.
- **About 400 MB of free disk space.** The embedding model is roughly 90 MB, its runtime brings the
  rest.
- **A one-time internet connection**, to download the model on first run. Everything after that is
  offline.
- **A folder of `.md` files.** Obsidian, Logseq, plain files, a docs directory; the tool does not
  care which, it just walks the folder.

## Install

```bash
git clone https://github.com/lpxAgentF/vaultseek.git
cd vaultseek
pip install -r requirements.txt
```

## Time to first result

Measured on a Windows laptop, Python 3.12, no GPU.

| Step | First run | Later runs |
|---|---|---|
| `pip install -r requirements.txt` | 1-2 min | - |
| `vaultseek index`, small vault (3 notes) | ~7 s, including model download | ~3 s |
| `vaultseek index`, 400 notes / 1,787 chunks | ~1 min 40 s | ~1 min 40 s |
| `vaultseek search "..."` | ~5 s | ~5 s |

**Realistically: about three minutes from `git clone` to your first search result on a small vault.**

Of that ~5 s search, 4 s is loading the embedding model into memory, which happens once per command.
Scoring 1,787 chunks takes 0.09 s. The tool is not slow at scale; Python process startup is the
floor.

## Use

```bash
# index the folder you are standing in
cd ~/notes
python vaultseek.py index

# then search it
python vaultseek.py search "what did I decide about pricing"
```

Point it somewhere else, from anywhere:

```bash
python vaultseek.py --vault ~/notes search "onboarding checklist" -k 10
```

Or set it once:

```bash
export VAULTSEEK_VAULT=~/notes     # Windows: setx VAULTSEEK_VAULT C:\notes
python vaultseek.py search "quarterly goals"
```

Useful flags:

| Flag | Does |
|---|---|
| `-k N` | number of results, default 5 |
| `--json` | machine-readable output, for piping into something else |
| `--snippet N` | snippet length in characters, default 200 |
| `--exclude DIR ...` | directory names to skip when indexing |
| `--index PATH` | keep the index file somewhere other than the vault |

Re-run `index` after you add or edit notes. The index is a snapshot, not a live view.

## The index file holds your notes in plain text

`vaultseek index` writes `.vaultseek-index.json` into your vault. It stores each chunk's vector
**and the chunk's text**. Anyone who reads that file can read your notes.

**If your vault is a git repository, add this to its `.gitignore` before you commit anything:**

```
.vaultseek-index.json
```

The tool prints this reminder every time it finishes indexing. This repository's own `.gitignore`
already excludes it.

## What it cannot do

Stated plainly so you can decide before installing, not after.

- **No incremental indexing.** Editing one note means re-embedding the whole vault. At 400 notes
  that is a hundred seconds. At 5,000 notes expect twenty minutes, and you will feel it.
- **Markdown only.** `.md` files. Not PDF, not `.txt`, not Word, not your web clipper's HTML.
- **The whole index loads into RAM on every search.** Fine into the low tens of thousands of chunks.
  This is not a vector database and will not behave like one at a million chunks.
- **No incremental updates, no daemon, no server.** Every command is a cold start, hence the 4 s.
- **Retrieval only.** It hands you passages. It does not summarise them or answer questions about
  them; there is no LLM in this tool.
- **English-centric.** The model is multilingual-ish in practice but was not chosen for that, and
  quality on non-English notes is untested.
- **Chunking is structural, not semantic.** It splits on markdown headings and then paragraphs at
  800 characters. A note with no headings and one enormous paragraph chunks badly.
- **Scores are relative, not absolute.** `0.61` is meaningful compared to the other results in the
  same query, not as a confidence value. There is no threshold below which a result is "wrong".

## Failure log

What was tried, what broke, and why the current shape is the shape.

- **A per-record Python loop for cosine similarity.** This is the obvious way to write it and it is
  what the first version did. Search on a 1,787-chunk vault took 6.8 s. Replacing it with a single
  numpy matrix product took scoring to 0.09 s, and identical scores confirmed the rewrite changed
  nothing but speed. Kept.
- **`--vault` accepted only after the subcommand.** The first version put the flag on the
  subparsers, so `vaultseek --vault ~/notes index` died with a confusing `invalid choice` error
  while `vaultseek index --vault ~/notes` worked. Both orderings are natural to type. Now both are
  accepted, using `argparse.SUPPRESS` so the subcommand copy does not clobber a value given before
  it.
- **Storing the index outside the vault**, in a cache directory. Rejected: it hides a file
  containing your note text somewhere you will forget about. Putting it in the vault where you can
  see it, and printing a gitignore warning, is the safer default. `--index` still lets you move it.
- **Incremental re-indexing by file hash.** Deliberately not built. It is the right next feature and
  it doubles the size of this program. If you want it, the change is: store `mtime` and a content
  hash per record, and re-embed only files whose hash moved.
- **A larger embedding model.** `all-MiniLM-L6-v2` is small, fast on CPU, and good enough that the
  retrieval examples above work. Bigger models were not benchmarked, so no claim is made either way.

## How it works

1. Walk the vault for `.md` files, skipping `.git`, `.obsidian`, `node_modules` and friends.
2. Split each note on markdown headings, then on paragraphs when a section exceeds 800 characters.
3. Embed every chunk with `all-MiniLM-L6-v2` via [fastembed](https://github.com/qdrant/fastembed),
   which runs ONNX on the CPU.
4. Write vectors plus text to one JSON file.
5. On search, embed the query and take the cosine similarity against all chunks in one matrix
   product, then return the top `k`.

That is the whole thing, in one file of a few hundred lines. It is meant to be read and modified.

## Licence and commercial use

MIT. Use it, fork it, ship it inside your own product, no permission needed. See [LICENSE](LICENSE).

If you want this shaped to your own setup, a hosted or managed version, or the same idea built
against a different corpus, that is work I take on commercially: **nirbhaym95@gmail.com**.
