#!/usr/bin/env python3
"""
vaultseek - local semantic search over a folder of markdown notes.

Embeddings run on your machine via fastembed (ONNX, all-MiniLM-L6-v2). No API key,
no network call at query time, no database. Your notes never leave the computer.

    vaultseek index                    build the index over your vault
    vaultseek search "your question"   search it

Run `vaultseek index` again after you add or edit notes; the index is a snapshot,
not a live view.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

__version__ = "1.0.1"

# Real notes contain arrows, curly quotes, maths symbols and emoji. A Windows
# console defaults to cp1252 and raises UnicodeEncodeError on all of them, which
# crashed a search whose only crime was matching a passage containing "≈".
# Keep the console's own encoding and replace what it cannot draw.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):  # non-standard stream, or already fine
        pass

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
INDEX_FILENAME = ".vaultseek-index.json"
MAX_CHUNK_CHARS = 800
MIN_CHUNK_CHARS = 15

# Directories that are never worth indexing. Add your own with --exclude.
DEFAULT_EXCLUDES = (
    ".git",
    ".obsidian",
    ".trash",
    ".vaultseek",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
)


def resolve_vault(cli_value: str | None) -> Path:
    """Vault path: --vault, else VAULTSEEK_VAULT, else the current directory."""
    raw = cli_value or os.environ.get("VAULTSEEK_VAULT") or "."
    vault = Path(raw).expanduser().resolve()
    if not vault.is_dir():
        sys.exit(f"vaultseek: not a directory: {vault}")
    return vault


def index_path_for(vault: Path, cli_value: str | None) -> Path:
    if cli_value:
        return Path(cli_value).expanduser().resolve()
    return vault / INDEX_FILENAME


def find_notes(vault: Path, excludes: tuple[str, ...]) -> list[Path]:
    excluded = set(excludes)
    found = []
    for path in vault.rglob("*.md"):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(vault).parts[:-1]
        if any(part in excluded for part in rel_parts):
            continue
        found.append(path)
    return sorted(found)


def chunk(text: str) -> list[str]:
    """Split a note on markdown headings, then on paragraphs when a section runs
    long. Smaller chunks make matches point at a specific passage rather than a
    whole file."""
    chunks: list[str] = []
    for section in re.split(r"\n(?=#{1,6}\s)", text):
        section = section.strip()
        if not section:
            continue
        if len(section) <= MAX_CHUNK_CHARS:
            chunks.append(section)
            continue
        buffer = ""
        for paragraph in section.split("\n\n"):
            if buffer and len(buffer) + len(paragraph) > MAX_CHUNK_CHARS:
                chunks.append(buffer.strip())
                buffer = ""
            buffer += paragraph + "\n\n"
        if buffer.strip():
            chunks.append(buffer.strip())
    return [c for c in chunks if len(c) > MIN_CHUNK_CHARS]


def load_model():
    try:
        from fastembed import TextEmbedding
    except ImportError:
        sys.exit(
            "vaultseek: fastembed is not installed.\n"
            f"  {Path(sys.executable).name} -m pip install -r requirements.txt"
        )
    return TextEmbedding(model_name=MODEL_NAME)


def rank(query_vector, records, k: int):
    """Cosine similarity of the query against every chunk at once.

    Scoring as one matrix product rather than a Python loop keeps search flat as
    the vault grows; a loop here is what makes naive versions crawl on big vaults.
    """
    import numpy as np

    matrix = np.asarray([r["vector"] for r in records], dtype=np.float32)
    query = np.asarray(query_vector, dtype=np.float32)

    matrix_norms = np.linalg.norm(matrix, axis=1)
    query_norm = float(np.linalg.norm(query))
    denom = matrix_norms * query_norm
    # Guard against zero-length vectors instead of dividing by zero.
    scores = np.divide(
        matrix @ query, denom, out=np.zeros(len(records), dtype=np.float32), where=denom > 0
    )

    k = min(k, len(records))
    top = np.argpartition(-scores, k - 1)[:k]
    top = top[np.argsort(-scores[top])]
    return [(float(scores[i]), records[i]) for i in top]


def cmd_index(args) -> None:
    vault = resolve_vault(args.vault)
    out_path = index_path_for(vault, args.index)
    excludes = tuple(args.exclude) if args.exclude else DEFAULT_EXCLUDES

    notes = find_notes(vault, excludes)
    if not notes:
        sys.exit(f"vaultseek: no .md files found under {vault}")

    records = []
    for note in notes:
        text = note.read_text(encoding="utf-8", errors="replace")
        rel = note.relative_to(vault).as_posix()
        for piece in chunk(text):
            records.append({"file": rel, "text": piece})

    if not records:
        sys.exit("vaultseek: found notes but no indexable text in them")

    print(f"Indexing {len(records)} chunks from {len(notes)} notes ...")
    print("First run downloads the embedding model (~90 MB); later runs are offline.")

    model = load_model()
    vectors = model.embed([r["text"] for r in records])
    for record, vector in zip(records, vectors):
        record["vector"] = [round(float(x), 6) for x in vector]

    payload = {
        "vaultseek_version": __version__,
        "model": MODEL_NAME,
        "records": records,
    }
    out_path.write_text(json.dumps(payload), encoding="utf-8")

    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"Wrote {out_path} ({len(records)} chunks, {size_mb:.1f} MB)")
    print(
        "\nNote: this index stores the TEXT of your notes alongside the vectors.\n"
        "Treat it as private. If your vault is a git repo, add this to .gitignore:\n"
        f"  {out_path.name}"
    )


def cmd_search(args) -> None:
    vault = resolve_vault(args.vault)
    idx_path = index_path_for(vault, args.index)

    if not idx_path.exists():
        sys.exit(f"vaultseek: no index at {idx_path}\n  run: vaultseek index")

    data = json.loads(idx_path.read_text(encoding="utf-8"))
    records = data.get("records", [])
    if not records:
        sys.exit("vaultseek: the index is empty; run: vaultseek index")

    if data.get("model") != MODEL_NAME:
        sys.exit(
            f"vaultseek: index was built with model {data.get('model')!r}, "
            f"this version uses {MODEL_NAME!r}.\n  rebuild it: vaultseek index"
        )

    model = load_model()
    query_vector = list(model.embed([args.query]))[0]

    scored = rank(query_vector, records, args.k)

    if args.json:
        print(
            json.dumps(
                [
                    {"score": round(s, 4), "file": r["file"], "text": r["text"]}
                    for s, r in scored
                ],
                indent=2,
            )
        )
        return

    print(f'\nQuery: "{args.query}"\n')
    for score, record in scored:
        snippet = " ".join(record["text"].split())[: args.snippet]
        print(f"  [{score:.2f}]  {record['file']}")
        print(f"          {snippet}\n")


def build_parser() -> argparse.ArgumentParser:
    # --vault / --index are accepted both before and after the subcommand, because
    # both readings are natural. SUPPRESS keeps the subcommand copy from clobbering
    # a value given ahead of it.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--vault",
        default=argparse.SUPPRESS,
        help="path to your notes folder (default: $VAULTSEEK_VAULT, else current directory)",
    )
    common.add_argument(
        "--index",
        default=argparse.SUPPRESS,
        help=f"path to the index file (default: <vault>/{INDEX_FILENAME})",
    )

    parser = argparse.ArgumentParser(
        prog="vaultseek",
        description="Local semantic search over a folder of markdown notes.",
        parents=[common],
    )
    parser.add_argument("--version", action="version", version=f"vaultseek {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    p_index = sub.add_parser("index", parents=[common], help="build or rebuild the index")
    p_index.add_argument(
        "--exclude",
        nargs="*",
        metavar="DIR",
        help=f"directory names to skip (default: {' '.join(DEFAULT_EXCLUDES)})",
    )
    p_index.set_defaults(func=cmd_index)

    p_search = sub.add_parser("search", parents=[common], help="search the index")
    p_search.add_argument("query", help="what you are looking for, in plain language")
    p_search.add_argument("-k", type=int, default=5, help="number of results (default: 5)")
    p_search.add_argument(
        "--snippet", type=int, default=200, help="snippet length in characters (default: 200)"
    )
    p_search.add_argument("--json", action="store_true", help="emit JSON instead of text")
    p_search.set_defaults(func=cmd_search)

    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    # Normalise the SUPPRESS-defaulted options so the commands can read them plainly.
    args.vault = getattr(args, "vault", None)
    args.index = getattr(args, "index", None)
    args.func(args)


if __name__ == "__main__":
    main()
