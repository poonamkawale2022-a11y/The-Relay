
import os
import re
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.pipeline.retrieval import BM25Retriever, load_chunks


# --------------------------------------------------
# 1. PROJECT CONFIGURATION
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")

CHUNKS_PATH = PROJECT_ROOT / "data" / "chunks.json"

MODEL_NAME = "openai/gpt-oss-20b"


# --------------------------------------------------
# 2. LOAD RESEARCH DATA
# --------------------------------------------------

if not CHUNKS_PATH.exists():
    raise FileNotFoundError(
        f"Chunk database not found: {CHUNKS_PATH}"
    )

chunks = load_chunks(CHUNKS_PATH)

if not chunks:
    raise ValueError("No research paper chunks were loaded.")

retriever = BM25Retriever(chunks)


# --------------------------------------------------
# 3. INITIALIZE FASTAPI
# --------------------------------------------------

app = FastAPI(
    title="The Relay API",
    description="Research assistant backend for three selected papers.",
    version="1.2.0",
)


# --------------------------------------------------
# 4. REQUEST MODEL
# --------------------------------------------------

class RetrieveRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)


# --------------------------------------------------
# 5. HELPER: PREPARE EVIDENCE
# --------------------------------------------------

def prepare_evidence(results):
    """
    Assign a unique evidence ID to each retrieved chunk.
    """

    evidence_parts = []
    evidence_map = {}

    for index, result in enumerate(results, start=1):

        evidence_id = f"E{index}"

        item = result.to_dict()

        evidence_map[evidence_id] = item

        evidence_parts.append(
            f"""
[{evidence_id}]
Paper: {item['title']}
arXiv ID: {item['arxiv_id']}
Version: {item['version']}
Page: {item['page_number']}
Chunk ID: {item['chunk_id']}
Evidence:
{item['text']}
"""
        )

    return "\n".join(evidence_parts), evidence_map


# --------------------------------------------------
# 6. HELPER: EXTRACT CITED EVIDENCE
# --------------------------------------------------

def extract_citations(answer, evidence_map):
    """
    Extract citations in these formats:

    [E1]
    [E1, E2]
    [E1, E2, E3]
    [E1-E3]
    [E1]–[E3]

    Only IDs present in evidence_map are valid.
    Duplicate IDs are removed while preserving order.
    """

    # Expand ranges written as [E1]–[E3].
    cross_bracket_range = re.compile(
        r"\[\s*E(\d+)\s*\]\s*[-–—]\s*\[\s*E?(\d+)\s*\]",
        flags=re.IGNORECASE,
    )

    def expand_cross_bracket_range(match):

        start = int(match.group(1))
        end = int(match.group(2))

        if abs(end - start) > 100:
            return f"[E{start}, E{end}]"

        step = 1 if end >= start else -1

        ids = [
            f"E{i}"
            for i in range(start, end + step, step)
        ]

        return "[" + ", ".join(ids) + "]"

    answer = cross_bracket_range.sub(
        expand_cross_bracket_range,
        answer,
    )

    # Extract all bracketed citation groups.
    citation_groups = re.findall(
        r"\[([^\]]+)\]",
        answer,
    )

    cited_ids = []

    for group in citation_groups:

        # Extract ranges such as E1-E3 or E1–E3.
        ranges = list(
            re.finditer(
                r"\bE(\d+)\s*[-–—]\s*E?(\d+)\b",
                group,
                flags=re.IGNORECASE,
            )
        )

        range_spans = []

        for match in ranges:

            start = int(match.group(1))
            end = int(match.group(2))

            range_spans.append(match.span())

            if abs(end - start) <= 100:

                step = 1 if end >= start else -1

                for number in range(
                    start,
                    end + step,
                    step,
                ):
                    cited_ids.append(f"E{number}")

            else:

                cited_ids.extend([
                    f"E{start}",
                    f"E{end}",
                ])

        # Remove ranges before extracting individual IDs.
        remaining_group = list(group)

        for start, end in reversed(range_spans):

            remaining_group[start:end] = (
                " " * (end - start)
            )

        remaining_group = "".join(remaining_group)

        # Extract individual IDs such as E1 and E2.
        individual_ids = re.findall(
            r"\bE\d+\b",
            remaining_group,
            flags=re.IGNORECASE,
        )

        cited_ids.extend(individual_ids)

    # Validate IDs and remove duplicates.
    valid_ids = []
    invalid_ids = []

    for evidence_id in cited_ids:

        normalized_id = evidence_id.upper()

        if normalized_id in evidence_map:

            if normalized_id not in valid_ids:
                valid_ids.append(normalized_id)

        else:

            if normalized_id not in invalid_ids:
                invalid_ids.append(normalized_id)

    # Build citation metadata.
    citations = []

    for evidence_id in valid_ids:

        item = evidence_map[evidence_id]

        citations.append({
            "evidence_id": evidence_id,
            "chunk_id": item["chunk_id"],
            "paper": item["title"],
            "arxiv_id": item["arxiv_id"],
            "version": item["version"],
            "page": item["page_number"],
            "filename": item["filename"],
        })

    return citations, invalid_ids


# --------------------------------------------------
# 7. HOME ENDPOINT
# --------------------------------------------------

@app.get("/")
def home():

    return {
        "message": "Welcome to The Relay API",
        "status": "running",
        "documentation": "/docs",
    }


# --------------------------------------------------
# 8. HEALTH ENDPOINT
# --------------------------------------------------

@app.get("/health")
def health():

    return {
        "status": "healthy",
        "total_chunks": len(chunks),
        "papers_loaded": len(
            {chunk.paper_id for chunk in chunks}
        ),
    }


# --------------------------------------------------
# 9. RETRIEVAL ENDPOINT
# --------------------------------------------------

@app.post("/retrieve")
def retrieve_evidence(request: RetrieveRequest):

    question = request.question.strip()

    if not question:

        raise HTTPException(
            status_code=400,
            detail="Question cannot be empty.",
        )

    results = retriever.search(
        question,
        top_k=request.top_k,
    )

    return {
        "question": question,
        "results_found": len(results),
        "results": [
            result.to_dict()
            for result in results
        ],
        "message": (
            "Evidence retrieved."
            if results
            else "No matching evidence found in the papers."
        ),
    }


# --------------------------------------------------
# 10. ASK ENDPOINT (RAG + GROQ)
# --------------------------------------------------

@app.post("/ask")
def ask_question(request: RetrieveRequest):

    question = request.question.strip()

    if not question:

        raise HTTPException(
            status_code=400,
            detail="Question cannot be empty.",
        )

    # STEP 1: RETRIEVE EVIDENCE

    results = retriever.search(
        question,
        top_k=request.top_k,
    )

    # STEP 2: REFUSE IF NO EVIDENCE EXISTS

    if not results:

        return {
            "status": "refused",
            "question": question,
            "answer": (
                "I cannot answer this question because "
                "the research papers do not contain "
                "matching evidence."
            ),
            "citations": [],
            "citation_count": 0,
        }

    # STEP 3: CHECK GROQ API KEY

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:

        raise HTTPException(
            status_code=503,
            detail="Groq API key is missing.",
        )

    # STEP 4: PREPARE LABELLED EVIDENCE

    context, evidence_map = prepare_evidence(results)

    # STEP 5: SEND REQUEST TO GROQ

    try:

        client = Groq(api_key=api_key)

        response = client.chat.completions.create(

            model=MODEL_NAME,

            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are The Relay, a research assistant "
                        "that answers questions using only the "
                        "supplied research evidence.\n\n"

                        "STRICT RULES:\n"
                        "1. Use only the supplied evidence.\n"
                        "2. Do not use outside knowledge.\n"
                        "3. Cite every factual claim using the "
                        "exact evidence ID provided, such as [E1].\n"
                        "4. Place citations immediately after "
                        "the claims they support.\n"
                        "5. Use only evidence IDs that actually "
                        "appear in the supplied context.\n"
                        "6. Never invent evidence IDs, page numbers, "
                        "paper titles or research findings.\n"
                        "7. Do not cite evidence that does not "
                        "support the associated claim.\n"
                        "8. If evidence is insufficient, clearly "
                        "state that you cannot answer the question.\n"
                        "9. Do not create a separate bibliography. "
                        "Use evidence IDs inline.\n"
                        "10. When citing multiple passages, use "
                        "separate IDs such as [E1, E2].\n"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Question:\n{question}\n\n"
                        f"Research evidence:\n{context}\n\n"
                        "Answer using the evidence and cite "
                        "supporting passages with their exact IDs."
                    ),
                },
            ],

            max_completion_tokens=2048,
            stream=False,
        )

        # STEP 6: EXTRACT ANSWER

        answer = response.choices[0].message.content

        if not answer or not answer.strip():

            return {
                "status": "incomplete",
                "question": question,
                "answer": "The model returned no visible answer.",
                "citations": [],
                "citation_count": 0,
            }

        answer = answer.strip()

        # STEP 7: DETECT REFUSAL

        refusal_phrases = [
            "cannot answer",
            "can't answer",
            "does not contain information",
            "insufficient evidence",
            "not enough information",
            "unable to answer",
        ]

        is_refusal = any(
            phrase in answer.lower()
            for phrase in refusal_phrases
        )

        if is_refusal:

            return {
                "status": "refused",
                "question": question,
                "answer": answer,
                "citations": [],
                "citation_count": 0,
            }

        # STEP 8: EXTRACT AND VALIDATE CITATIONS

        citations, invalid_ids = extract_citations(
            answer,
            evidence_map,
        )

        # STEP 9: DETERMINE ANSWER COMPLETENESS

        if not citations or invalid_ids:

            status = "incomplete"

        else:

            status = "success"

        # STEP 10: TOKEN USAGE

        usage = response.usage

        # STEP 11: RETURN FINAL RESPONSE

        return {
            "status": status,
            "question": question,
            "answer": answer,
            "citations": citations,
            "citation_count": len(citations),
            "citation_validation": {
                "valid_evidence_ids": [
                    citation["evidence_id"]
                    for citation in citations
                ],
                "invalid_evidence_ids": invalid_ids,
                "all_references_valid": not invalid_ids,
            },
            "usage": {
                "prompt_tokens": (
                    usage.prompt_tokens if usage else None
                ),
                "completion_tokens": (
                    usage.completion_tokens if usage else None
                ),
                "total_tokens": (
                    usage.total_tokens if usage else None
                ),
            },
        }

    except HTTPException:
        raise

    except Exception as error:

        print(
            f"Groq request failed: "
            f"{type(error).__name__}: {error}"
        )

        raise HTTPException(
            status_code=502,
            detail=(
                f"Groq request failed: "
                f"{type(error).__name__}"
            ),
        )
