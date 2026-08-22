# AGENTS.md

Instructions for an AI assistant setting this up or working on it. Read `README.md` for the full
picture; this file is the short, unambiguous version.

## What this is

A single-file Python CLI that does semantic search over a folder of markdown notes. Embeddings run
locally via `fastembed` (ONNX, `all-MiniLM-L6-v2`). No API key, no server, no database.

## Setting it up for someone

The person you are helping may not be technical. Do the steps for them and tell them what happened
in plain language, rather than handing back a list of commands.

1. Check the Python version. Needs 3.9 or newer.
   - macOS and Linux: `python3 --version`
   - Windows: `python --version`
   - On macOS, bare `python` often does not exist. Use `python3` throughout.
2. Install the dependencies from inside the repo folder:
   `python3 -m pip install -r requirements.txt` (use `python` on Windows).
   This pulls `fastembed` and `numpy`, roughly 400 MB with the runtime. It is not quick; say so
   before starting rather than leaving them watching a silent terminal.
3. Ask them where their notes live. Do not guess, and do not default to the repo folder.
4. Build the index: `python3 vaultseek.py --vault <their-folder> index`
   The first run downloads a ~90 MB model. Everything after that is offline.
5. Show it working with a real question about their own notes, not a generic one.

## Running it

```
python3 vaultseek.py --vault <folder> index                     # build or rebuild
python3 vaultseek.py --vault <folder> search "a question" -k 5   # search
```

`--vault` works before or after the subcommand. `$VAULTSEEK_VAULT` sets it permanently. `--json`
gives machine-readable output if you are piping this into something else.

## Things to tell them, unprompted

- **The index contains their note text, not just vectors.** If their notes folder is a git
  repository, add `.vaultseek-index.json` to its `.gitignore` before they commit anything. The tool
  prints this reminder too; do not let it scroll past unread.
- **The index is a snapshot.** They must re-run `index` after editing notes, or results go stale.
- **Re-indexing is not incremental.** The whole vault is re-embedded each time. Around 400 notes
  takes roughly a hundred seconds; a few thousand notes will take real minutes.

## Expected failure modes

| Symptom | Cause and fix |
|---|---|
| `command not found: python` on macOS | Use `python3`. |
| Progress bars and an `unauthenticated requests` warning on first index | Normal. That is Hugging Face downloading the model, not an error. Reassure them. |
| `no index at ...` | They have not run `index` yet, or they pointed `--vault` somewhere different from last time. |
| `not a directory` | The vault path is wrong. Ask again rather than guessing. |
| Results feel random on a tiny vault | Expected. With only a handful of chunks the scores sit low and close together. It sharpens as the vault grows. |

## If you are modifying this repo

- Keep it dependency-light and single-file. The point is that a person can read the whole thing.
- Scoring is one numpy matrix product. Do not replace it with a per-record Python loop; that was the
  original implementation and it was roughly seventy times slower.
- Never commit `.vaultseek-index.json`, or any file matching `*-index.json`.
- The README's benchmark numbers are measured, not estimated. If you change anything that affects
  speed, re-measure rather than adjusting the numbers to look right.
