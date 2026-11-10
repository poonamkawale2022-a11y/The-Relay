
import os
import re
import ssl
from pathlib import Path

from dotenv import load_dotenv
from groq import Groq
import httpx

from fastapi import FastAPI, HTTPException, UploadFile, File, Query
from pydantic import BaseModel, Field

from app.pipeline.retrieval import BM25Retriever, load_chunks
from app.services.document_service import (
    process_uploaded_pdf,
    get_all_corpus_documents,
    DocumentValidationError,
)
from app.services.graph_service import KnowledgeGraphService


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

graph_service = KnowledgeGraphService()


# --------------------------------------------------
# 4. REQUEST MODEL
# --------------------------------------------------

class RetrieveRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)


class IngestGraphRequest(BaseModel):
    paper_id: str | None = None
    reingest_all: bool = False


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


def create_groq_client(api_key: str):
    """
    Initialize Groq client with system SSL context to support environments
    with enterprise certificates or antivirus SSL scanning.
    """

    try:
        ssl_context = ssl.create_default_context()
        http_client = httpx.Client(
            verify=ssl_context,
            timeout=httpx.Timeout(60.0, connect=10.0),
        )
        return Groq(api_key=api_key, http_client=http_client)
    except TypeError:
        return Groq(api_key=api_key)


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

        client = create_groq_client(api_key)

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

        cause = getattr(error, "__cause__", None)
        cause_msg = f" (cause: {type(cause).__name__}: {cause})" if cause else ""

        print(
            f"Groq request failed: "
            f"{type(error).__name__}: {error}{cause_msg}"
        )

        raise HTTPException(
            status_code=502,
            detail=(
                f"Groq request failed: "
                f"{type(error).__name__}"
            ),
        )


# --------------------------------------------------
# 11. PDF UPLOAD ENDPOINT
# --------------------------------------------------

@app.post("/upload")
async def upload_pdf(file: UploadFile = File(...)):
    """Upload and process a research paper PDF."""
    global chunks, retriever

    filename = file.filename or "uploaded_paper.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Invalid file type. Only PDF documents are supported.",
        )

    try:
        file_bytes = await file.read()
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Failed to read uploaded file: {exc}",
        )

    try:
        result = process_uploaded_pdf(
            file_bytes=file_bytes,
            original_filename=filename,
            project_root=PROJECT_ROOT,
        )
    except DocumentValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Error processing document: {exc}",
        )

    # If it is a new paper, update in-memory BM25 index and chunks immediately
    graph_status = "skipped_offline"
    if not result.is_duplicate:
        chunks.extend(result.chunks)
        retriever = BM25Retriever(chunks)

        # Attempt graph ingestion if Neo4j is connected
        conn = graph_service.check_connection()
        if conn.get("connected"):
            try:
                from app.services.document_service import load_json_data
                data_dir = PROJECT_ROOT / "data"
                extracted_db = load_json_data(data_dir / "extracted_pages.json")
                for p in extracted_db.get("papers", []):
                    if p.get("paper_id") == result.paper_id:
                        graph_service.ingest_paper(p, [c.to_dict() for c in result.chunks])
                        graph_status = "synced"
                        break
            except Exception as g_exc:
                graph_status = f"failed: {g_exc}"
        else:
            graph_status = "neo4j_offline"
    else:
        graph_status = "already_indexed"

    return {
        "status": result.status,
        "paper_id": result.paper_id,
        "title": result.title,
        "filename": result.filename,
        "arxiv_id": result.arxiv_id,
        "version": result.version,
        "page_count": result.page_count,
        "non_empty_page_count": result.non_empty_page_count,
        "chunk_count": result.chunk_count,
        "is_duplicate": result.is_duplicate,
        "message": result.message,
        "graph_ingestion_status": graph_status,
    }


# --------------------------------------------------
# 12. CORPUS LIBRARY ENDPOINT
# --------------------------------------------------

@app.get("/papers")
def list_papers():
    """Return all indexed papers in the research corpus with real document statistics."""
    corpus_papers = get_all_corpus_documents(PROJECT_ROOT)
    return {
        "papers": corpus_papers,
        "total_papers": len(corpus_papers),
        "total_chunks": len(chunks),
    }


# --------------------------------------------------
# 13. KNOWLEDGE GRAPH ENDPOINTS
# --------------------------------------------------

@app.get("/graph/health")
def graph_health():
    """Check Neo4j database connection health."""
    return graph_service.check_connection()


@app.get("/graph/stats")
def graph_stats():
    """Return node and relationship statistics from Neo4j."""
    conn = graph_service.check_connection()
    if not conn.get("connected"):
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Neo4j graph database is not connected.",
                "connection": conn,
            },
        )
    try:
        return graph_service.get_stats()
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Neo4j query error: {exc}",
        )


@app.get("/graph/data")
def graph_data(
    paper_id: str | None = Query(default=None),
    node_type: str | None = Query(default=None),
    limit: int = Query(default=150, ge=1, le=500),
    skip: int = Query(default=0, ge=0),
):
    """Retrieve nodes and edges for research graph visualization."""
    conn = graph_service.check_connection()
    if not conn.get("connected"):
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Neo4j graph database is not connected.",
                "connection": conn,
            },
        )
    try:
        return graph_service.get_graph_data(
            paper_id=paper_id,
            node_type=node_type,
            limit=limit,
            skip=skip,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Neo4j query error: {exc}",
        )


@app.get("/graph/node/{node_id}")
def graph_node_details(node_id: str):
    """Retrieve details for a specific graph node and its neighbors."""
    conn = graph_service.check_connection()
    if not conn.get("connected"):
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Neo4j graph database is not connected.",
                "connection": conn,
            },
        )
    try:
        details = graph_service.get_node_details(node_id)
        if details is None:
            raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found.")
        return details
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Neo4j query error: {exc}",
        )


@app.post("/graph/ingest")
def trigger_graph_ingest(request: IngestGraphRequest | None = None):
    """Trigger ingestion of corpus papers into Neo4j graph database."""
    conn = graph_service.check_connection()
    if not conn.get("connected"):
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Cannot ingest into Neo4j: database is not connected.",
                "connection": conn,
            },
        )
    try:
        result = graph_service.ingest_corpus(PROJECT_ROOT)
        return result
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Graph ingestion failed: {exc}",
        )
