"""Tests for chunking and baseline BM25 retrieval.

Run from the project root with:

    .\\venv\\Scripts\\python.exe -m unittest discover -s backend\\tests -v
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.pipeline.retrieval import (  # noqa: E402
    BM25Retriever,
    retrieve,
    tokenize_for_retrieval,
)
from app.services.chunker import (  # noqa: E402
    ChunkingConfig,
    chunk_paper,
    chunk_papers,
    split_text_into_chunks,
)


def make_paper(
    *,
    paper_id: str = "paper_a",
    title: str = "Paper A",
    arxiv_id: str = "1111.11111",
    version: int = 1,
    filename: str = "paper_a.pdf",
    pages: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    """Build a minimal paper object using the extraction JSON schema."""

    return {
        "paper_id": paper_id,
        "title": title,
        "arxiv_id": arxiv_id,
        "version": version,
        "filename": filename,
        "pages": pages or [],
    }


def words(prefix: str, count: int) -> list[str]:
    """Return distinct, readable test tokens."""

    return [f"{prefix}{index}" for index in range(count)]


class ChunkOverlapTests(unittest.TestCase):
    def test_overlap_repeats_exact_boundary_tokens(self) -> None:
        tokens = words("w", 35)
        text = " ".join(tokens)

        chunks = split_text_into_chunks(text, chunk_size=10, overlap=3)

        self.assertEqual(len(chunks), 5)
        self.assertEqual(chunks[0].split(), tokens[:10])

        for previous, current in zip(chunks, chunks[1:]):
            self.assertEqual(current.split()[:3], previous.split()[-3:])

        for chunk in chunks[:-1]:
            self.assertEqual(len(chunk.split()), 10)

        covered = {token for chunk in chunks for token in chunk.split()}
        self.assertEqual(covered, set(tokens))

    def test_chunks_are_unmodified_substrings(self) -> None:
        text = "Alpha  beta\nGamma\t delta epsilon zeta eta theta"
        chunks = split_text_into_chunks(text, chunk_size=3, overlap=1)

        for chunk in chunks:
            self.assertIn(chunk, text)

    def test_invalid_overlap_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            split_text_into_chunks("one two three", chunk_size=3, overlap=3)

        with self.assertRaises(ValueError):
            split_text_into_chunks("one two three", chunk_size=3, overlap=-1)


class ChunkMetadataTests(unittest.TestCase):
    def test_metadata_and_page_numbers_are_preserved(self) -> None:
        page_one = " ".join(words("p1_", 12))
        page_two = " ".join(words("p2_", 12))
        paper = make_paper(
            paper_id="paper_meta",
            title="Metadata Paper",
            arxiv_id="2222.22222",
            version=4,
            filename="metadata.pdf",
            pages=[
                {"page_number": 1, "text": page_one},
                {"page_number": 2, "text": page_two},
            ],
        )

        chunks = chunk_paper(paper, ChunkingConfig(chunk_size=5, overlap=1))

        self.assertGreater(len(chunks), 2)
        self.assertEqual(len({chunk.chunk_id for chunk in chunks}), len(chunks))

        for chunk in chunks:
            self.assertEqual(chunk.paper_id, "paper_meta")
            self.assertEqual(chunk.title, "Metadata Paper")
            self.assertEqual(chunk.arxiv_id, "2222.22222")
            self.assertEqual(chunk.version, 4)
            self.assertEqual(chunk.filename, "metadata.pdf")
            self.assertIn(chunk.page_number, {1, 2})
            self.assertEqual(chunk.token_count, len(chunk.text.split()))

            original_page = page_one if chunk.page_number == 1 else page_two
            self.assertIn(chunk.text, original_page)

        for page_number in (1, 2):
            page_chunks = [
                chunk for chunk in chunks if chunk.page_number == page_number
            ]
            self.assertEqual(
                [chunk.chunk_index for chunk in page_chunks],
                list(range(len(page_chunks))),
            )

    def test_papers_are_never_combined(self) -> None:
        paper_a = make_paper(
            paper_id="paper_alpha",
            title="Alpha Paper",
            arxiv_id="3333.33333",
            filename="alpha.pdf",
            pages=[{"page_number": 1, "text": " ".join(words("alpha", 20))}],
        )
        paper_b = make_paper(
            paper_id="paper_beta",
            title="Beta Paper",
            arxiv_id="4444.44444",
            filename="beta.pdf",
            pages=[{"page_number": 1, "text": " ".join(words("beta", 20))}],
        )

        chunks = chunk_papers(
            [paper_a, paper_b],
            config=ChunkingConfig(chunk_size=6, overlap=2),
        )

        self.assertEqual(len({chunk.chunk_id for chunk in chunks}), len(chunks))

        for chunk in chunks:
            if chunk.paper_id == "paper_alpha":
                self.assertNotIn("beta", chunk.text)
                self.assertTrue(all(token.startswith("alpha") for token in chunk.text.split()))
            elif chunk.paper_id == "paper_beta":
                self.assertNotIn("alpha", chunk.text)
                self.assertTrue(all(token.startswith("beta") for token in chunk.text.split()))
            else:
                self.fail(f"Unexpected paper_id: {chunk.paper_id}")


class EmptyTextTests(unittest.TestCase):
    def test_empty_and_whitespace_pages_produce_no_chunks(self) -> None:
        self.assertEqual(split_text_into_chunks(""), [])
        self.assertEqual(split_text_into_chunks("  \n\t "), [])

        paper = make_paper(
            pages=[
                {"page_number": 1, "text": ""},
                {"page_number": 2, "text": " \n\t "},
                {"page_number": 3, "text": "real content on this page"},
            ]
        )

        chunks = chunk_paper(paper, ChunkingConfig(chunk_size=10, overlap=2))

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].page_number, 3)
        self.assertEqual(chunks[0].text, "real content on this page")


def build_retrieval_chunks():
    """Build chunks with clearly different topics for ranking tests."""

    paper_a = make_paper(
        paper_id="paper_transformer",
        title="Transformer Paper",
        arxiv_id="5555.55555",
        version=1,
        filename="transformer.pdf",
        pages=[
            {
                "page_number": 3,
                "text": (
                    "Transformer self attention mechanisms scale sequence "
                    "models for translation"
                ),
            }
        ],
    )
    paper_b = make_paper(
        paper_id="paper_speech",
        title="Speech Paper",
        arxiv_id="6666.66666",
        version=2,
        filename="speech.pdf",
        pages=[
            {
                "page_number": 7,
                "text": (
                    "Speech text foundation model supports real time "
                    "dialogue audio"
                ),
            }
        ],
    )
    paper_c = make_paper(
        paper_id="paper_attention",
        title="Attention Paper",
        arxiv_id="7777.77777",
        version=3,
        filename="attention.pdf",
        pages=[
            {
                "page_number": 11,
                "text": (
                    "Attention lets a model focus on relevant sequence "
                    "positions"
                ),
            }
        ],
    )

    return chunk_papers(
        [paper_a, paper_b, paper_c],
        config=ChunkingConfig(chunk_size=50, overlap=5),
    )


class RetrievalTests(unittest.TestCase):
    def test_bm25_ranks_the_most_relevant_chunk_first(self) -> None:
        chunks = build_retrieval_chunks()
        results = retrieve("transformer attention", chunks, top_k=2)

        self.assertGreaterEqual(len(results), 1)
        self.assertEqual(results[0].title, "Transformer Paper")
        self.assertGreater(results[0].score, 0.0)
        self.assertEqual(results[0].paper_id, "paper_transformer")
        self.assertEqual(results[0].arxiv_id, "5555.55555")
        self.assertEqual(results[0].version, 1)
        self.assertEqual(results[0].filename, "transformer.pdf")
        self.assertEqual(results[0].page_number, 3)
        self.assertEqual(results[0].chunk_index, 0)

        self.assertEqual(
            [result.score for result in results],
            sorted((result.score for result in results), reverse=True),
        )

    def test_top_k_is_configurable(self) -> None:
        chunks = build_retrieval_chunks()
        retriever = BM25Retriever(chunks)

        self.assertEqual(len(retriever.search("attention", top_k=1)), 1)
        self.assertEqual(len(retriever.search("attention", top_k=5)), 2)

        with self.assertRaises(ValueError):
            retriever.search("attention", top_k=0)

    def test_no_meaningful_matches_returns_empty(self) -> None:
        chunks = build_retrieval_chunks()

        self.assertEqual(retrieve("quantum biology", chunks), [])
        self.assertEqual(retrieve("the and of", chunks), [])
        self.assertEqual(retrieve("", chunks), [])
        self.assertEqual(retrieve("   \n\t", chunks), [])

    def test_scores_and_metadata_are_serializable(self) -> None:
        chunks = build_retrieval_chunks()
        result = retrieve("speech dialogue", chunks, top_k=1)[0]

        data = result.to_dict()
        self.assertEqual(data["title"], "Speech Paper")
        self.assertEqual(data["page_number"], 7)
        self.assertEqual(data["chunk_id"], result.chunk_id)
        self.assertIsInstance(data["score"], float)
        self.assertGreater(data["score"], 0.0)

    def test_retrieval_tokenizer_removes_stopwords(self) -> None:
        self.assertEqual(tokenize_for_retrieval("The transformer and attention!"),
                         ["transformer", "attention"])


if __name__ == "__main__":
    unittest.main()
