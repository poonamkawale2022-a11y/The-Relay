"""Structured research extraction models, prompt, parsing, and grounding checks."""

from __future__ import annotations

import json
import re
from typing import Annotated, Any, Mapping

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)


ShortText = Annotated[str, Field(min_length=1, max_length=4000)]


class SupportingEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: ShortText
    evidence_id: str = Field(min_length=1, max_length=16)
    source: str = Field(min_length=1, max_length=500)

    @field_validator("evidence_id")
    @classmethod
    def normalize_evidence_id(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not re.fullmatch(r"E\d+", normalized):
            raise ValueError("evidence_id must look like E1, E2, ...")
        return normalized


class StructuredResearch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_title: ShortText
    research_problem: ShortText
    methodology: ShortText
    key_contributions: list[ShortText] = Field(min_length=1, max_length=12)
    limitations: list[ShortText] = Field(min_length=1, max_length=12)
    supporting_evidence: list[SupportingEvidence] = Field(
        min_length=1,
        max_length=24,
    )


class StructuredExtractionError(Exception):
    def __init__(
        self,
        message: str,
        *,
        category: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.details = details or []


STRUCTURED_EXTRACTION_PROMPT = """You are The Relay's structured research extractor.

Use ONLY the supplied evidence from the selected paper. Never use outside
knowledge, and do not invent claims, citations, evidence IDs, page numbers,
or paper titles.

Return ONE valid JSON object with exactly this shape:

{
  "paper_title": "string",
  "research_problem": "string",
  "methodology": "string",
  "key_contributions": ["string"],
  "limitations": ["string"],
  "supporting_evidence": [
    {
      "claim": "string",
      "evidence_id": "string",
      "source": "string"
    }
  ]
}

Rules:
1. Return JSON only. Do not wrap it in markdown or add commentary.
2. Use only evidence IDs that appear in the supplied evidence, such as E1.
3. Each supporting_evidence item must use an evidence_id that directly
   supports its claim.
4. Set source to the exact paper title shown in the selected paper metadata.
5. Be concise: research_problem and methodology at most 2 sentences each;
   provide 2 to 5 key contributions and 1 to 3 limitations, each at most 20
   words; provide 2 to 6 supporting_evidence items, each claim at most 25
   words.
6. For any field the evidence does not support, write:
   "Information unavailable in the retrieved evidence." If a list has no
   supported entries, return that sentence as its only item.
7. Never fabricate contributions or limitations merely to fill the schema,
   and keep every claim grounded in the supplied evidence text.
"""


def build_extraction_messages(
    paper_title: str,
    context: str,
) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": STRUCTURED_EXTRACTION_PROMPT},
        {
            "role": "user",
            "content": (
                f"Selected paper title:\n{paper_title}\n\n"
                f"Research evidence:\n{context}\n\n"
                "Extract the structured research analysis as strict JSON."
            ),
        },
    ]


def _strip_code_fences(text: str) -> str:
    stripped = text.strip().lstrip("\ufeff")
    fence = re.compile(
        r"^```[a-zA-Z0-9_-]*\s*\n?(.*?)\n?```$",
        flags=re.DOTALL,
    )
    match = fence.match(stripped)
    if match:
        return match.group(1).strip()
    return stripped


def _unwrap_payload(payload: Any) -> Any:
    if not isinstance(payload, dict):
        return payload
    for key in ("extraction", "structured", "result"):
        nested = payload.get(key)
        if isinstance(nested, dict) and "paper_title" in nested:
            return nested
    return payload


def extract_json_object(raw_response: str) -> dict[str, Any]:
    if not isinstance(raw_response, str) or not raw_response.strip():
        raise StructuredExtractionError(
            "The model returned an empty structured response.",
            category="invalid_model_response",
        )

    candidate = _strip_code_fences(raw_response)
    start = candidate.find("{")
    if start < 0:
        raise StructuredExtractionError(
            "The model response did not contain a JSON object.",
            category="invalid_model_response",
        )

    decoder = json.JSONDecoder()
    try:
        payload, _ = decoder.raw_decode(candidate[start:])
    except json.JSONDecodeError as exc:
        raise StructuredExtractionError(
            (
                "The model returned malformed JSON at line "
                f"{exc.lineno}, column {exc.colno}."
            ),
            category="invalid_model_response",
        ) from exc

    payload = _unwrap_payload(payload)
    if not isinstance(payload, dict):
        raise StructuredExtractionError(
            "The model response was not a JSON object.",
            category="invalid_model_response",
        )
    return payload


def parse_structured_response(raw_response: str) -> StructuredResearch:
    payload = extract_json_object(raw_response)
    try:
        return StructuredResearch.model_validate(payload)
    except ValidationError as exc:
        details = [
            {
                "location": ".".join(
                    str(part) for part in error.get("loc", ())
                ),
                "message": error.get("msg", "invalid value"),
                "type": error.get("type", "validation_error"),
            }
            for error in exc.errors(include_url=False)
        ]
        raise StructuredExtractionError(
            "The model JSON did not match the required research schema.",
            category="invalid_model_response",
            details=details,
        ) from exc


def validate_extraction_grounding(
    extraction: StructuredResearch,
    evidence_map: Mapping[str, Mapping[str, Any]],
    paper_title: str,
) -> tuple[StructuredResearch, dict[str, Any]]:
    invalid_ids = sorted(
        {
            item.evidence_id
            for item in extraction.supporting_evidence
            if item.evidence_id not in evidence_map
        }
    )
    if invalid_ids:
        raise StructuredExtractionError(
            (
                "The model referenced evidence IDs that were not retrieved: "
                + ", ".join(invalid_ids)
            ),
            category="invalid_evidence",
            details=[{"invalid_evidence_ids": invalid_ids}],
        )

    source_corrections = 0
    grounded_items: list[SupportingEvidence] = []
    for item in extraction.supporting_evidence:
        evidence = evidence_map[item.evidence_id]
        actual_source = str(evidence.get("title") or paper_title)
        if item.source.strip() != actual_source:
            source_corrections += 1
        grounded_items.append(
            item.model_copy(update={"source": actual_source})
        )

    grounded = extraction.model_copy(
        update={
            "paper_title": paper_title,
            "supporting_evidence": grounded_items,
        }
    )

    metadata = {
        "evidence_ids": sorted(
            {item.evidence_id for item in grounded_items},
            key=lambda value: int(value[1:]),
        ),
        "source_corrections": source_corrections,
        "title_normalized": extraction.paper_title != paper_title,
    }
    return grounded, metadata
