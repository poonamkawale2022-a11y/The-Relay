"""Generate retrieval chunks for The Relay.

This runner reads ``data/extracted_pages.json``, splits each page into
overlapping chunks, and writes ``data/chunks.json``. It does not modify the
extracted pages file.

Run from the project root with:

    .\\venv\\Scripts\\python.exe backend\\app\\chunk_papers.py

Optional chunk settings:

    .\\venv\\Scripts\\python.exe backend\\app\\chunk_papers.py --chunk-size 300 --overlap 45

Chunk sizes use the whitespace-based token approximation documented in
``app/services/chunker.py``.
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.chunker import (  # noqa: E402
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    Chunk,
    ChunkingConfig,
    ChunkingError,
    chunk_papers,
    load_extracted_pages,
    save_chunks,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
INPUT_PATH = PROJECT_ROOT / "data" / "extracted_pages.json"
OUTPUT_PATH = PROJECT_ROOT / "data" / "chunks.json"


def parse_args() -> argparse.Namespace:
    """Parse command-line chunk settings."""

    parser = argparse.ArgumentParser(
        description="Split extracted paper pages into overlapping chunks."
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help=f"Approximate tokens per chunk (default: {DEFAULT_CHUNK_SIZE}).",
    )
    parser.add_argument(
        "--overlap",
        type=int,
        default=DEFAULT_CHUNK_OVERLAP,
        help=f"Approximate overlap tokens (default: {DEFAULT_CHUNK_OVERLAP}).",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=INPUT_PATH,
        help=f"Extracted pages JSON path (default: {INPUT_PATH}).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=OUTPUT_PATH,
        help=f"Chunks JSON output path (default: {OUTPUT_PATH}).",
    )
    return parser.parse_args()


def print_summary(
    chunks: list[Chunk],
    config: ChunkingConfig,
    output_path: Path,
) -> None:
    """Print actual chunk counts grouped by paper."""

    print("\nChunking summary")
    print("=" * 72)
    print(f"Chunk size (approximate tokens): {config.chunk_size}")
    print(f"Overlap (approximate tokens): {config.overlap}")

    counts = Counter(chunk.paper_id for chunk in chunks)
    titles = {chunk.paper_id: chunk.title for chunk in chunks}

    for paper_id, count in counts.items():
        print(f"Title: {titles[paper_id]}")
        print(f"  paper_id: {paper_id}")
        print(f"  Chunks: {count}")

    print(f"Total chunks: {len(chunks)}")
    print(f"Output written to: {output_path}")


def main() -> int:
    """Run chunk generation and return a process exit code."""

    args = parse_args()

    try:
        config = ChunkingConfig(
            chunk_size=args.chunk_size,
            overlap=args.overlap,
        )
        papers = load_extracted_pages(args.input)
        chunks = chunk_papers(papers, config=config)
        save_chunks(chunks, args.output)
    except (ChunkingError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print_summary(chunks, config, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
