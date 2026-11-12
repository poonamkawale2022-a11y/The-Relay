
"""Manual smoke test for the BM25 retrieval pipeline."""

from pathlib import Path

from app.pipeline.retrieval import load_chunks, BM25Retriever


# Resolve the project root independently of the working directory.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHUNKS_PATH = PROJECT_ROOT / "data" / "chunks.json"


def main() -> None:
    """Load the existing chunks and test three research questions."""

    if not CHUNKS_PATH.is_file():
        raise FileNotFoundError(
            f"Chunks file not found: {CHUNKS_PATH}"
        )

    # Load the currently indexed paper chunks.
    chunks = load_chunks(CHUNKS_PATH)

    # Create the BM25 retriever.
    retriever = BM25Retriever(chunks)

    questions = [
        "How does self-attention work in the Transformer architecture?",
        "How does Moshi perform real-time speech dialogue?",
        "What is dynamic chunking in hierarchical sequence modeling?",
    ]

    print("Total chunks:", len(chunks))

    for question in questions:
        print("\n" + "=" * 80)
        print("QUESTION:", question)
        print("=" * 80)

        results = retriever.search(question, top_k=3)

        if not results:
            print("No matching evidence found.")
            continue

        for result in results:
            print(f"\nScore: {result.score:.3f}")
            print("Paper:", result.title)
            print("arXiv:", result.arxiv_id)
            print("Version:", result.version)
            print("Page:", result.page_number)
            print("Evidence:", result.text[:350])


# Prevent the demo from running during pytest collection.
if __name__ == "__main__":
    main()

