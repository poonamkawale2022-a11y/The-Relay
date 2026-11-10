
import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.services.chunker import (
    Chunk,
    ChunkingConfig,
    ChunkingError,
    ExtractedPagesFormatError,
    build_chunks,
    chunk_paper,
    chunk_papers,
    count_approximate_tokens,
    load_extracted_pages,
    save_chunks,
    split_text_into_chunks,
)


@pytest.fixture
def sample_paper():
    return {
        "paper_id": "attention-paper",
        "title": "Attention Is All You Need",
        "arxiv_id": "1706.03762",
        "version": 1,
        "filename": "attention.pdf",
        "pages": [
            {
                "page_number": 1,
                "text": "one two three four five six",
            },
            {
                "page_number": 2,
                "text": "seven eight nine",
            },
        ],
    }


@pytest.fixture
def sample_chunk():
    return Chunk(
        chunk_id="attention-paper:p0001:c0000",
        paper_id="attention-paper",
        title="Attention Is All You Need",
        arxiv_id="1706.03762",
        version=1,
        filename="attention.pdf",
        page_number=1,
        chunk_index=0,
        text="one two three",
        token_count=3,
    )


# --------------------------------------------------
# 1. TOKEN COUNTING
# --------------------------------------------------

def test_count_approximate_tokens():
    assert count_approximate_tokens("one two three") == 3


def test_count_approximate_tokens_empty_text():
    assert count_approximate_tokens("") == 0


def test_count_approximate_tokens_whitespace():
    assert count_approximate_tokens("   \n   ") == 0


def test_count_approximate_tokens_punctuation():
    assert count_approximate_tokens("Hello, world! How are you?") == 5


# --------------------------------------------------
# 2. CHUNKING CONFIGURATION
# --------------------------------------------------

def test_default_chunking_config():
    config = ChunkingConfig()

    assert config.chunk_size == 400
    assert config.overlap == 60


def test_valid_custom_chunking_config():
    config = ChunkingConfig(
        chunk_size=100,
        overlap=20,
    )

    assert config.chunk_size == 100
    assert config.overlap == 20


@pytest.mark.parametrize(
    "chunk_size, overlap",
    [
        (0, 0),
        (-1, 0),
        (10, -1),
        (10, 10),
        (10, 11),
        (1, 1),
        (1.5, 0),
        (10, 1.5),
    ],
)
def test_invalid_chunking_config(chunk_size, overlap):
    with pytest.raises(ValueError):
        ChunkingConfig(
            chunk_size=chunk_size,
            overlap=overlap,
        )


# --------------------------------------------------
# 3. TEXT SPLITTING
# --------------------------------------------------

def test_split_text_into_chunks_empty_text():
    assert split_text_into_chunks("") == []


def test_split_text_into_chunks_whitespace():
    assert split_text_into_chunks("   \n   ") == []


def test_split_text_into_chunks_single_chunk():
    result = split_text_into_chunks(
        "one two three",
        chunk_size=5,
        overlap=1,
    )

    assert result == ["one two three"]


def test_split_text_into_chunks_multiple_chunks():
    result = split_text_into_chunks(
        "one two three four five six seven",
        chunk_size=3,
        overlap=1,
    )

    assert result == [
        "one two three",
        "three four five",
        "five six seven",
    ]


def test_split_text_into_chunks_without_overlap():
    result = split_text_into_chunks(
        "one two three four",
        chunk_size=2,
        overlap=0,
    )

    assert result == [
        "one two",
        "three four",
    ]


def test_split_text_preserves_original_content():
    original = "  alpha,  beta\n gamma!  delta "

    result = split_text_into_chunks(
        original,
        chunk_size=2,
        overlap=0,
    )

    assert result == [
        "alpha,  beta",
        "gamma!  delta",
    ]


def test_split_text_chunks_respect_chunk_size():
    result = split_text_into_chunks(
        "one two three four five six",
        chunk_size=3,
        overlap=1,
    )

    for chunk in result:
        assert count_approximate_tokens(chunk) <= 3


# --------------------------------------------------
# 4. CHUNK MODEL
# --------------------------------------------------

def test_chunk_to_dict(sample_chunk):
    result = sample_chunk.to_dict()

    assert result["chunk_id"] == sample_chunk.chunk_id
    assert result["title"] == sample_chunk.title
    assert result["text"] == sample_chunk.text
    assert result["token_count"] == 3
    assert result["char_count"] == len(sample_chunk.text)


def test_chunk_from_dict(sample_chunk):
    result = Chunk.from_dict(sample_chunk.to_dict())

    assert result == sample_chunk


def test_chunk_from_dict_rejects_non_mapping():
    with pytest.raises(ExtractedPagesFormatError):
        Chunk.from_dict("invalid")


@pytest.mark.parametrize(
    "field",
    [
        "chunk_id",
        "paper_id",
        "title",
        "arxiv_id",
        "filename",
    ],
)
def test_chunk_from_dict_rejects_missing_string_fields(
    sample_chunk,
    field,
):
    data = sample_chunk.to_dict()
    del data[field]

    with pytest.raises(ExtractedPagesFormatError):
        Chunk.from_dict(data)


def test_chunk_from_dict_rejects_invalid_version(sample_chunk):
    data = sample_chunk.to_dict()
    data["version"] = 0

    with pytest.raises(ExtractedPagesFormatError):
        Chunk.from_dict(data)


def test_chunk_from_dict_rejects_invalid_page_number(sample_chunk):
    data = sample_chunk.to_dict()
    data["page_number"] = 0

    with pytest.raises(ExtractedPagesFormatError):
        Chunk.from_dict(data)


def test_chunk_from_dict_rejects_negative_chunk_index(sample_chunk):
    data = sample_chunk.to_dict()
    data["chunk_index"] = -1

    with pytest.raises(ExtractedPagesFormatError):
        Chunk.from_dict(data)


def test_chunk_from_dict_rejects_negative_token_count(sample_chunk):
    data = sample_chunk.to_dict()
    data["token_count"] = -1

    with pytest.raises(ExtractedPagesFormatError):
        Chunk.from_dict(data)


# --------------------------------------------------
# 5. SINGLE PAPER CHUNKING
# --------------------------------------------------

def test_chunk_paper_generates_chunks(sample_paper):
    config = ChunkingConfig(
        chunk_size=3,
        overlap=1,
    )

    result = chunk_paper(sample_paper, config)

    assert len(result) == 4


def test_chunk_paper_preserves_metadata(sample_paper):
    config = ChunkingConfig(
        chunk_size=3,
        overlap=1,
    )

    result = chunk_paper(sample_paper, config)

    first_chunk = result[0]

    assert first_chunk.paper_id == "attention-paper"
    assert first_chunk.title == "Attention Is All You Need"
    assert first_chunk.arxiv_id == "1706.03762"
    assert first_chunk.version == 1
    assert first_chunk.filename == "attention.pdf"


def test_chunk_paper_does_not_cross_page_boundaries(sample_paper):
    config = ChunkingConfig(
        chunk_size=3,
        overlap=1,
    )

    result = chunk_paper(sample_paper, config)

    page_numbers = [chunk.page_number for chunk in result]

    assert page_numbers == [1, 1, 1, 2]


def test_chunk_paper_generates_unique_chunk_ids(sample_paper):
    result = chunk_paper(
        sample_paper,
        ChunkingConfig(chunk_size=3, overlap=1),
    )

    ids = [chunk.chunk_id for chunk in result]

    assert len(ids) == len(set(ids))


def test_chunk_paper_preserves_chunk_indices(sample_paper):
    result = chunk_paper(
        sample_paper,
        ChunkingConfig(chunk_size=3, overlap=1),
    )

    assert [chunk.chunk_index for chunk in result] == [0, 1, 2, 0]


def test_chunk_paper_empty_pages():
    paper = {
        "paper_id": "empty-paper",
        "title": "Empty Paper",
        "arxiv_id": "1234.5678",
        "version": 1,
        "filename": "empty.pdf",
        "pages": [
            {"page_number": 1, "text": ""},
            {"page_number": 2, "text": "   "},
        ],
    }

    assert chunk_paper(paper) == []


def test_chunk_paper_rejects_non_mapping():
    with pytest.raises(ExtractedPagesFormatError):
        chunk_paper("invalid")


def test_chunk_paper_rejects_missing_pages(sample_paper):
    del sample_paper["pages"]

    with pytest.raises(ExtractedPagesFormatError):
        chunk_paper(sample_paper)


def test_chunk_paper_rejects_invalid_page_entry(sample_paper):
    sample_paper["pages"] = [None]

    with pytest.raises(ExtractedPagesFormatError):
        chunk_paper(sample_paper)


def test_chunk_paper_rejects_duplicate_page_numbers(sample_paper):
    sample_paper["pages"].append(
        {
            "page_number": 1,
            "text": "duplicate page",
        }
    )

    with pytest.raises(ExtractedPagesFormatError):
        chunk_paper(sample_paper)


def test_chunk_paper_rejects_invalid_page_number(sample_paper):
    sample_paper["pages"][0]["page_number"] = 0

    with pytest.raises(ExtractedPagesFormatError):
        chunk_paper(sample_paper)


def test_chunk_paper_rejects_non_string_page_text(sample_paper):
    sample_paper["pages"][0]["text"] = 123

    with pytest.raises(ExtractedPagesFormatError):
        chunk_paper(sample_paper)


# --------------------------------------------------
# 6. MULTIPLE PAPER CHUNKING
# --------------------------------------------------

def test_chunk_papers_processes_multiple_papers(sample_paper):
    second_paper = {
        **sample_paper,
        "paper_id": "second-paper",
        "title": "Second Research Paper",
    }

    result = chunk_papers(
        [sample_paper, second_paper],
        ChunkingConfig(chunk_size=3, overlap=1),
    )

    assert len(result) == 8

    paper_ids = {chunk.paper_id for chunk in result}

    assert paper_ids == {
        "attention-paper",
        "second-paper",
    }


def test_chunk_papers_rejects_duplicate_paper_ids(sample_paper):
    with pytest.raises(ExtractedPagesFormatError):
        chunk_papers([sample_paper, sample_paper])


@pytest.mark.parametrize(
    "papers",
    [
        "invalid",
        b"invalid",
        None,
        123,
    ],
)
def test_chunk_papers_rejects_invalid_input(papers):
    with pytest.raises(ExtractedPagesFormatError):
        chunk_papers(papers)


# --------------------------------------------------
# 7. LOADING EXTRACTED PAGES
# --------------------------------------------------

def test_load_extracted_pages(tmp_path, sample_paper):
    file_path = tmp_path / "extracted_pages.json"

    file_path.write_text(
        json.dumps({"papers": [sample_paper]}),
        encoding="utf-8",
    )

    result = load_extracted_pages(file_path)

    assert len(result) == 1
    assert result[0]["paper_id"] == "attention-paper"


def test_load_extracted_pages_rejects_missing_file(tmp_path):
    file_path = tmp_path / "missing.json"

    with pytest.raises(ChunkingError):
        load_extracted_pages(file_path)


def test_load_extracted_pages_rejects_invalid_json(tmp_path):
    file_path = tmp_path / "invalid.json"
    file_path.write_text("{invalid json", encoding="utf-8")

    with pytest.raises(ExtractedPagesFormatError):
        load_extracted_pages(file_path)


def test_load_extracted_pages_rejects_invalid_root(tmp_path):
    file_path = tmp_path / "invalid_root.json"
    file_path.write_text("[]", encoding="utf-8")

    with pytest.raises(ExtractedPagesFormatError):
        load_extracted_pages(file_path)


def test_load_extracted_pages_rejects_missing_papers(tmp_path):
    file_path = tmp_path / "missing_papers.json"
    file_path.write_text(
        json.dumps({"documents": []}),
        encoding="utf-8",
    )

    with pytest.raises(ExtractedPagesFormatError):
        load_extracted_pages(file_path)


# --------------------------------------------------
# 8. SAVING CHUNKS
# --------------------------------------------------

def test_save_chunks_creates_json_file(tmp_path, sample_chunk):
    output_path = tmp_path / "output" / "chunks.json"

    save_chunks([sample_chunk], output_path)

    assert output_path.exists()

    payload = json.loads(
        output_path.read_text(encoding="utf-8")
    )

    assert len(payload["chunks"]) == 1
    assert payload["chunks"][0]["chunk_id"] == sample_chunk.chunk_id


def test_save_chunks_supports_empty_list(tmp_path):
    output_path = tmp_path / "empty_chunks.json"

    save_chunks([], output_path)

    payload = json.loads(
        output_path.read_text(encoding="utf-8")
    )

    assert payload == {"chunks": []}


def test_save_chunks_rejects_unwritable_destination(
    tmp_path,
    sample_chunk,
):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")

    output_path = blocker / "chunks.json"

    with pytest.raises(ChunkingError):
        save_chunks([sample_chunk], output_path)


# --------------------------------------------------
# 9. COMPLETE BUILD PIPELINE
# --------------------------------------------------

def test_build_chunks_end_to_end(tmp_path, sample_paper):
    input_path = tmp_path / "extracted_pages.json"
    output_path = tmp_path / "chunks.json"

    input_path.write_text(
        json.dumps({"papers": [sample_paper]}),
        encoding="utf-8",
    )

    result = build_chunks(
        input_path,
        output_path,
        ChunkingConfig(chunk_size=3, overlap=1),
    )

    assert len(result) == 4
    assert output_path.exists()

    payload = json.loads(
        output_path.read_text(encoding="utf-8")
    )

    assert len(payload["chunks"]) == 4
    assert payload["chunks"][0]["title"] == "Attention Is All You Need"
