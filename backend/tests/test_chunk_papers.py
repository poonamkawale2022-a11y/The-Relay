from argparse import Namespace
from pathlib import Path
import sys

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.services.chunker import Chunk, ChunkingConfig, ChunkingError
from app import chunk_papers as runner


def make_chunks():
    """Create sample chunks for runner tests."""
    return [
        Chunk(
            chunk_id="paper-1:p0001:c0000",
            paper_id="paper-1",
            title="Attention Is All You Need",
            arxiv_id="1706.03762",
            version=1,
            filename="attention.pdf",
            page_number=1,
            chunk_index=0,
            text="First research chunk.",
            token_count=3,
        ),
        Chunk(
            chunk_id="paper-1:p0001:c0001",
            paper_id="paper-1",
            title="Attention Is All You Need",
            arxiv_id="1706.03762",
            version=1,
            filename="attention.pdf",
            page_number=1,
            chunk_index=1,
            text="Second research chunk.",
            token_count=3,
        ),
        Chunk(
            chunk_id="paper-2:p0001:c0000",
            paper_id="paper-2",
            title="Moshi",
            arxiv_id="2410.00000",
            version=1,
            filename="moshi.pdf",
            page_number=1,
            chunk_index=0,
            text="Third research chunk.",
            token_count=3,
        ),
    ]


# --------------------------------------------------
# ARGUMENT PARSING
# --------------------------------------------------

def test_parse_args_uses_default_values(monkeypatch):
    monkeypatch.setattr("sys.argv", ["chunk_papers.py"])

    args = runner.parse_args()

    assert args.chunk_size == runner.DEFAULT_CHUNK_SIZE
    assert args.overlap == runner.DEFAULT_CHUNK_OVERLAP
    assert args.input == runner.INPUT_PATH
    assert args.output == runner.OUTPUT_PATH


def test_parse_args_accepts_custom_chunk_settings(monkeypatch):
    monkeypatch.setattr(
        "sys.argv",
        ["chunk_papers.py", "--chunk-size", "300", "--overlap", "45"],
    )

    args = runner.parse_args()

    assert args.chunk_size == 300
    assert args.overlap == 45


def test_parse_args_accepts_custom_paths(monkeypatch, tmp_path):
    input_path = tmp_path / "input.json"
    output_path = tmp_path / "output.json"

    monkeypatch.setattr(
        "sys.argv",
        [
            "chunk_papers.py",
            "--input", str(input_path),
            "--output", str(output_path),
        ],
    )

    args = runner.parse_args()

    assert args.input == input_path
    assert args.output == output_path


def test_parse_args_accepts_all_custom_arguments(monkeypatch, tmp_path):
    input_path = tmp_path / "pages.json"
    output_path = tmp_path / "chunks.json"

    monkeypatch.setattr(
        "sys.argv",
        [
            "chunk_papers.py",
            "--chunk-size", "250",
            "--overlap", "30",
            "--input", str(input_path),
            "--output", str(output_path),
        ],
    )

    args = runner.parse_args()

    assert args.chunk_size == 250
    assert args.overlap == 30
    assert args.input == input_path
    assert args.output == output_path


# --------------------------------------------------
# SUMMARY OUTPUT
# --------------------------------------------------

def test_print_summary_displays_chunk_counts(capsys, tmp_path):
    chunks = make_chunks()
    config = ChunkingConfig(chunk_size=400, overlap=60)
    output_path = tmp_path / "chunks.json"

    runner.print_summary(chunks, config, output_path)

    output = capsys.readouterr().out

    assert "Chunking summary" in output
    assert "Chunk size (approximate tokens): 400" in output
    assert "Overlap (approximate tokens): 60" in output
    assert "Attention Is All You Need" in output
    assert "paper-1" in output
    assert "Chunks: 2" in output
    assert "Moshi" in output
    assert "paper-2" in output
    assert "Chunks: 1" in output
    assert "Total chunks: 3" in output
    assert str(output_path) in output


def test_print_summary_handles_empty_chunks(capsys, tmp_path):
    config = ChunkingConfig(chunk_size=400, overlap=60)
    output_path = tmp_path / "chunks.json"

    runner.print_summary([], config, output_path)

    output = capsys.readouterr().out

    assert "Chunking summary" in output
    assert "Total chunks: 0" in output
    assert str(output_path) in output


# --------------------------------------------------
# MAIN FUNCTION - SUCCESS
# --------------------------------------------------

def test_main_successfully_generates_chunks(monkeypatch, capsys, tmp_path):
    chunks = make_chunks()
    input_path = tmp_path / "extracted_pages.json"
    output_path = tmp_path / "chunks.json"

    monkeypatch.setattr(
        runner,
        "parse_args",
        lambda: Namespace(
            chunk_size=300,
            overlap=45,
            input=input_path,
            output=output_path,
        ),
    )

    calls = {}

    def fake_load(path):
        calls["input"] = path
        return [{"paper_id": "paper-1"}]

    def fake_chunk(papers, config):
        calls["papers"] = papers
        calls["config"] = config
        return chunks

    def fake_save(result, path):
        calls["chunks"] = result
        calls["output"] = path

    monkeypatch.setattr(runner, "load_extracted_pages", fake_load)
    monkeypatch.setattr(runner, "chunk_papers", fake_chunk)
    monkeypatch.setattr(runner, "save_chunks", fake_save)

    result = runner.main()
    captured = capsys.readouterr()

    assert result == 0
    assert calls["input"] == input_path
    assert calls["output"] == output_path
    assert calls["chunks"] == chunks
    assert calls["config"].chunk_size == 300
    assert calls["config"].overlap == 45
    assert "Total chunks: 3" in captured.out
    assert captured.err == ""


def test_main_uses_default_chunk_settings(monkeypatch, capsys, tmp_path):
    output_path = tmp_path / "chunks.json"

    monkeypatch.setattr(
        runner,
        "parse_args",
        lambda: Namespace(
            chunk_size=runner.DEFAULT_CHUNK_SIZE,
            overlap=runner.DEFAULT_CHUNK_OVERLAP,
            input=tmp_path / "input.json",
            output=output_path,
        ),
    )

    captured_config = {}

    monkeypatch.setattr(
        runner,
        "load_extracted_pages",
        lambda path: [],
    )

    def fake_chunk(papers, config):
        captured_config["config"] = config
        return []

    monkeypatch.setattr(runner, "chunk_papers", fake_chunk)
    monkeypatch.setattr(runner, "save_chunks", lambda chunks, path: None)

    result = runner.main()

    assert result == 0
    assert captured_config["config"].chunk_size == runner.DEFAULT_CHUNK_SIZE
    assert captured_config["config"].overlap == runner.DEFAULT_CHUNK_OVERLAP
    assert "Total chunks: 0" in capsys.readouterr().out


# --------------------------------------------------
# MAIN FUNCTION - CONFIGURATION ERRORS
# --------------------------------------------------

@pytest.mark.parametrize(
    ("chunk_size", "overlap"),
    [
        (0, 0),
        (-1, 0),
        (100, -1),
        (100, 100),
        (50, 60),
    ],
)
def test_main_returns_one_for_invalid_configuration(
    monkeypatch, capsys, tmp_path, chunk_size, overlap
):
    monkeypatch.setattr(
        runner,
        "parse_args",
        lambda: Namespace(
            chunk_size=chunk_size,
            overlap=overlap,
            input=tmp_path / "input.json",
            output=tmp_path / "output.json",
        ),
    )

    result = runner.main()
    captured = capsys.readouterr()

    assert result == 1
    assert "ERROR:" in captured.err
    assert captured.out == ""


# --------------------------------------------------
# MAIN FUNCTION - PIPELINE ERRORS
# --------------------------------------------------

def test_main_returns_one_when_loading_extracted_pages_fails(
    monkeypatch, capsys, tmp_path
):
    monkeypatch.setattr(
        runner,
        "parse_args",
        lambda: Namespace(
            chunk_size=400,
            overlap=60,
            input=tmp_path / "missing.json",
            output=tmp_path / "chunks.json",
        ),
    )

    def fail_loading(path):
        raise ChunkingError("Could not load extracted pages")

    monkeypatch.setattr(runner, "load_extracted_pages", fail_loading)

    result = runner.main()
    captured = capsys.readouterr()

    assert result == 1
    assert "ERROR: Could not load extracted pages" in captured.err
    assert captured.out == ""


def test_main_returns_one_when_chunking_fails(
    monkeypatch, capsys, tmp_path
):
    monkeypatch.setattr(
        runner,
        "parse_args",
        lambda: Namespace(
            chunk_size=400,
            overlap=60,
            input=tmp_path / "input.json",
            output=tmp_path / "chunks.json",
        ),
    )

    monkeypatch.setattr(
        runner,
        "load_extracted_pages",
        lambda path: [{"paper_id": "paper-1"}],
    )

    def fail_chunking(papers, config):
        raise ChunkingError("Chunk generation failed")

    monkeypatch.setattr(runner, "chunk_papers", fail_chunking)

    result = runner.main()
    captured = capsys.readouterr()

    assert result == 1
    assert "ERROR: Chunk generation failed" in captured.err
    assert captured.out == ""


def test_main_returns_one_when_saving_chunks_fails(
    monkeypatch, capsys, tmp_path
):
    monkeypatch.setattr(
        runner,
        "parse_args",
        lambda: Namespace(
            chunk_size=400,
            overlap=60,
            input=tmp_path / "input.json",
            output=tmp_path / "chunks.json",
        ),
    )

    monkeypatch.setattr(
        runner,
        "load_extracted_pages",
        lambda path: [],
    )

    monkeypatch.setattr(
        runner,
        "chunk_papers",
        lambda papers, config: [],
    )

    def fail_saving(chunks, path):
        raise ChunkingError("Could not save chunks")

    monkeypatch.setattr(runner, "save_chunks", fail_saving)

    result = runner.main()
    captured = capsys.readouterr()

    assert result == 1
    assert "ERROR: Could not save chunks" in captured.err
    assert captured.out == ""


def test_main_returns_one_for_value_error(
    monkeypatch, capsys, tmp_path
):
    monkeypatch.setattr(
        runner,
        "parse_args",
        lambda: Namespace(
            chunk_size=400,
            overlap=60,
            input=tmp_path / "input.json",
            output=tmp_path / "chunks.json",
        ),
    )

    def fail_loading(path):
        raise ValueError("Invalid extracted pages format")

    monkeypatch.setattr(runner, "load_extracted_pages", fail_loading)

    result = runner.main()
    captured = capsys.readouterr()

    assert result == 1
    assert "ERROR: Invalid extracted pages format" in captured.err
    assert captured.out == ""


# --------------------------------------------------
# PROJECT PATHS
# --------------------------------------------------

def test_project_paths_point_to_data_directory():
    assert runner.INPUT_PATH == (
        runner.PROJECT_ROOT / "data" / "extracted_pages.json"
    )

    assert runner.OUTPUT_PATH == (
        runner.PROJECT_ROOT / "data" / "chunks.json"
    )