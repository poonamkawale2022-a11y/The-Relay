
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

# Make the backend application importable from the project root.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import extract_papers
from app.services.pdf_extractor import (
    PDFExtractionError,
    PDFFileNotFoundError,
)


# --------------------------------------------------
# TEST HELPERS
# --------------------------------------------------

def make_fake_paper(title="Test Paper"):
    """Create a lightweight fake extracted paper."""

    metadata = SimpleNamespace(title=title)

    return SimpleNamespace(
        metadata=metadata,
        page_count=5,
        non_empty_page_count=4,
        total_characters=1200,
        to_dict=lambda: {
            "metadata": {"title": title},
            "pages": [{"page_number": 1, "text": "Example text"}],
        },
    )


# --------------------------------------------------
# 1. REQUIRED PAPER VALIDATION
# --------------------------------------------------

def test_validate_required_papers_passes_when_all_exist(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(extract_papers, "PAPERS_DIR", tmp_path)

    for spec in extract_papers.PAPER_SPECS:
        (tmp_path / spec.filename).touch()

    extract_papers.validate_required_papers()


def test_validate_required_papers_raises_when_files_are_missing(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(extract_papers, "PAPERS_DIR", tmp_path)

    with pytest.raises(PDFFileNotFoundError) as exc_info:
        extract_papers.validate_required_papers()

    message = str(exc_info.value)

    for spec in extract_papers.PAPER_SPECS:
        assert spec.filename in message


def test_validate_required_papers_reports_only_missing_files(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(extract_papers, "PAPERS_DIR", tmp_path)

    first_spec = extract_papers.PAPER_SPECS[0]
    (tmp_path / first_spec.filename).touch()

    with pytest.raises(PDFFileNotFoundError) as exc_info:
        extract_papers.validate_required_papers()

    message = str(exc_info.value)

    assert first_spec.filename not in message

    for spec in extract_papers.PAPER_SPECS[1:]:
        assert spec.filename in message


# --------------------------------------------------
# 2. EXTRACT ALL PAPERS
# --------------------------------------------------

def test_extract_all_papers_extracts_all_required_papers(
    monkeypatch
):
    fake_papers = [
        make_fake_paper("Paper 1"),
        make_fake_paper("Paper 2"),
        make_fake_paper("Paper 3"),
    ]

    monkeypatch.setattr(
        extract_papers,
        "validate_required_papers",
        Mock(),
    )

    extract_mock = Mock(side_effect=fake_papers)

    monkeypatch.setattr(
        extract_papers,
        "extract_pdf",
        extract_mock,
    )

    result = extract_papers.extract_all_papers()

    assert result == fake_papers
    assert extract_mock.call_count == 3


def test_extract_all_papers_uses_correct_pdf_paths(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(extract_papers, "PAPERS_DIR", tmp_path)

    monkeypatch.setattr(
        extract_papers,
        "validate_required_papers",
        Mock(),
    )

    extract_mock = Mock(
        side_effect=[
            make_fake_paper("Paper 1"),
            make_fake_paper("Paper 2"),
            make_fake_paper("Paper 3"),
        ]
    )

    monkeypatch.setattr(
        extract_papers,
        "extract_pdf",
        extract_mock,
    )

    extract_papers.extract_all_papers()

    actual_paths = [
        call.args[0]
        for call in extract_mock.call_args_list
    ]

    expected_paths = [
        tmp_path / spec.filename
        for spec in extract_papers.PAPER_SPECS
    ]

    assert actual_paths == expected_paths


def test_extract_all_papers_preserves_paper_order(
    monkeypatch
):
    monkeypatch.setattr(
        extract_papers,
        "validate_required_papers",
        Mock(),
    )

    fake_papers = [
        make_fake_paper("Paper 1"),
        make_fake_paper("Paper 2"),
        make_fake_paper("Paper 3"),
    ]

    monkeypatch.setattr(
        extract_papers,
        "extract_pdf",
        Mock(side_effect=fake_papers),
    )

    result = extract_papers.extract_all_papers()

    assert [
        paper.metadata.title for paper in result
    ] == ["Paper 1", "Paper 2", "Paper 3"]


def test_extract_all_papers_stops_when_extraction_fails(
    monkeypatch
):
    monkeypatch.setattr(
        extract_papers,
        "validate_required_papers",
        Mock(),
    )

    extract_mock = Mock(
        side_effect=PDFExtractionError("Extraction failed")
    )

    monkeypatch.setattr(
        extract_papers,
        "extract_pdf",
        extract_mock,
    )

    with pytest.raises(PDFExtractionError):
        extract_papers.extract_all_papers()

    assert extract_mock.call_count == 1


# --------------------------------------------------
# 3. BUILD JSON OUTPUT
# --------------------------------------------------

def test_build_output_returns_papers_list():
    papers = [
        make_fake_paper("Paper 1"),
        make_fake_paper("Paper 2"),
    ]

    result = extract_papers.build_output(papers)

    assert "papers" in result
    assert len(result["papers"]) == 2
    assert result["papers"][0]["metadata"]["title"] == "Paper 1"
    assert result["papers"][1]["metadata"]["title"] == "Paper 2"


def test_build_output_returns_empty_list_for_no_papers():
    result = extract_papers.build_output([])

    assert result == {"papers": []}


# --------------------------------------------------
# 4. SAVE JSON OUTPUT
# --------------------------------------------------

def test_save_output_creates_json_file(tmp_path):
    output_path = tmp_path / "data" / "extracted_pages.json"

    papers = [make_fake_paper("Test Paper")]

    extract_papers.save_output(papers, output_path)

    assert output_path.exists()

    saved_data = json.loads(
        output_path.read_text(encoding="utf-8")
    )

    assert "papers" in saved_data
    assert len(saved_data["papers"]) == 1
    assert (
        saved_data["papers"][0]["metadata"]["title"]
        == "Test Paper"
    )


def test_save_output_creates_missing_parent_directories(tmp_path):
    output_path = (
        tmp_path
        / "new"
        / "nested"
        / "directory"
        / "output.json"
    )

    extract_papers.save_output(
        [make_fake_paper()],
        output_path,
    )

    assert output_path.exists()


def test_save_output_preserves_unicode(tmp_path):
    output_path = tmp_path / "output.json"

    paper = SimpleNamespace(
        to_dict=lambda: {
            "title": "Moshi: संवाद",
        }
    )

    extract_papers.save_output([paper], output_path)

    content = output_path.read_text(encoding="utf-8")

    assert "संवाद" in content
    assert "\\u" not in content


def test_save_output_raises_readable_error_when_write_fails(
    monkeypatch, tmp_path
):
    output_path = tmp_path / "output.json"

    def failing_write(*args, **kwargs):
        raise OSError("Disk is full")

    monkeypatch.setattr(
        Path,
        "write_text",
        failing_write,
    )

    with pytest.raises(PDFExtractionError) as exc_info:
        extract_papers.save_output(
            [make_fake_paper()],
            output_path,
        )

    assert "Could not write extraction output" in str(
        exc_info.value
    )
    assert "Disk is full" in str(exc_info.value)


# --------------------------------------------------
# 5. PRINT EXTRACTION SUMMARY
# --------------------------------------------------

def test_print_summary_displays_paper_statistics(capsys):
    papers = [
        make_fake_paper("Attention Is All You Need"),
        make_fake_paper("Moshi"),
    ]

    output_path = Path("data/extracted_pages.json")

    extract_papers.print_summary(papers, output_path)

    captured = capsys.readouterr()

    assert "Extraction summary" in captured.out
    assert "Attention Is All You Need" in captured.out
    assert "Moshi" in captured.out
    assert "Pages: 5" in captured.out
    assert "Non-empty pages: 4" in captured.out
    assert "Total extracted characters: 1200" in captured.out
    assert str(output_path) in captured.out


# --------------------------------------------------
# 6. MAIN FUNCTION
# --------------------------------------------------

def test_main_returns_zero_when_extraction_succeeds(
    monkeypatch
):
    papers = [make_fake_paper()]

    monkeypatch.setattr(
        extract_papers,
        "extract_all_papers",
        Mock(return_value=papers),
    )

    save_mock = Mock()
    summary_mock = Mock()

    monkeypatch.setattr(
        extract_papers,
        "save_output",
        save_mock,
    )

    monkeypatch.setattr(
        extract_papers,
        "print_summary",
        summary_mock,
    )

    result = extract_papers.main()

    assert result == 0
    save_mock.assert_called_once_with(
        papers,
        extract_papers.OUTPUT_PATH,
    )
    summary_mock.assert_called_once_with(
        papers,
        extract_papers.OUTPUT_PATH,
    )


def test_main_returns_one_when_extraction_fails(
    monkeypatch, capsys
):
    monkeypatch.setattr(
        extract_papers,
        "extract_all_papers",
        Mock(
            side_effect=PDFExtractionError(
                "PDF extraction failed"
            )
        ),
    )

    result = extract_papers.main()

    captured = capsys.readouterr()

    assert result == 1
    assert "ERROR:" in captured.err
    assert "PDF extraction failed" in captured.err


def test_main_returns_one_when_saving_fails(
    monkeypatch, capsys
):
    papers = [make_fake_paper()]

    monkeypatch.setattr(
        extract_papers,
        "extract_all_papers",
        Mock(return_value=papers),
    )

    monkeypatch.setattr(
        extract_papers,
        "save_output",
        Mock(
            side_effect=PDFExtractionError(
                "Could not save output"
            )
        ),
    )

    result = extract_papers.main()

    captured = capsys.readouterr()

    assert result == 1
    assert "Could not save output" in captured.err


def test_main_does_not_print_summary_when_extraction_fails(
    monkeypatch
):
    monkeypatch.setattr(
        extract_papers,
        "extract_all_papers",
        Mock(
            side_effect=PDFExtractionError("Extraction failed")
        ),
    )

    summary_mock = Mock()

    monkeypatch.setattr(
        extract_papers,
        "print_summary",
        summary_mock,
    )

    result = extract_papers.main()

    assert result == 1
    summary_mock.assert_not_called()
