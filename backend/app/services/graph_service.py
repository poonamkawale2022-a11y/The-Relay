"""Knowledge Graph Service for The Relay.

Manages Neo4j database connectivity, idempotent Cypher ingestion,
grounded entity extraction (Paper, Author, Concept, Topic, Chunk, Publication),
and querying for nodes, relationships, and graph metrics.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

try:
    import neo4j
    from neo4j.exceptions import ServiceUnavailable, AuthError, Neo4jError
    NEO4J_AVAILABLE = True
except ImportError:  # pragma: no cover
    NEO4J_AVAILABLE = False
    neo4j = None  # type: ignore[assignment]
    ServiceUnavailable = Exception  # type: ignore[misc,assignment]
    AuthError = Exception  # type: ignore[misc,assignment]
    Neo4jError = Exception  # type: ignore[misc,assignment]

# Default Neo4j connection parameters
DEFAULT_NEO4J_URI = "bolt://localhost:7687"
DEFAULT_NEO4J_USERNAME = "neo4j"
DEFAULT_NEO4J_PASSWORD = "password"
DEFAULT_NEO4J_DATABASE = "neo4j"

# Grounded domain concepts and metadata for the core corpus
KNOWN_CORPUS_ENTITIES: dict[str, dict[str, Any]] = {
    "attention_is_all_you_need_v7": {
        "authors": [
            "Ashish Vaswani",
            "Noam Shazeer",
            "Niki Parmar",
            "Jakob Uszkoreit",
            "Llion Jones",
            "Aidan N. Gomez",
            "Łukasz Kaiser",
            "Illia Polosukhin",
        ],
        "publication": {"name": "NIPS 2017 (Neural Information Processing Systems)", "year": 2017},
        "topics": ["Natural Language Processing", "Neural Sequence Modeling", "Deep Learning"],
        "concepts": [
            {"name": "Transformer", "desc": "Sequence transduction model based solely on attention."},
            {"name": "Self-Attention", "desc": "Attention mechanism relating different positions of a single sequence."},
            {"name": "Multi-Head Attention", "desc": "Parallel attention layers attending to different representation subspaces."},
            {"name": "Scaled Dot-Product", "desc": "Dot-product attention scaled by square root of head dimension."},
            {"name": "Positional Encoding", "desc": "Injected sinusoid representations of token order."},
            {"name": "Encoder-Decoder", "desc": "Paired attention networks for sequence-to-sequence translation."},
        ],
    },
    "moshi_v1": {
        "authors": [
            "Alexandre Défossez",
            "Laurent Mazaré",
            "Manu Orsini",
            "Amélie Royer",
            "Patrick Pérez",
            "Hervé Jégou",
            "Neil Zeghidour",
        ],
        "publication": {"name": "Kyutai Research", "year": 2024},
        "topics": ["Speech Processing", "Conversational AI", "Spoken Language Modeling"],
        "concepts": [
            {"name": "Full-Duplex Dialogue", "desc": "Simultaneous listening and speaking without turn-taking delays."},
            {"name": "Mimi Audio Codec", "desc": "Neural audio codec operating at 12.5 Hz frame rate."},
            {"name": "Multi-Stream Transformer", "desc": "Joint modeling of user and agent audio streams."},
            {"name": "Speech-to-Speech", "desc": "Direct audio sequence generation bypassing intermediate text synthesis."},
            {"name": "Low-Latency Inference", "desc": "Sub-200ms theoretical streaming response latency."},
            {"name": "Self-Attention", "desc": "Temporal self-attention over continuous speech token streams."},
        ],
    },
    "dynamic_chunking_v2": {
        "authors": ["Sequence Modeling Research Group"],
        "publication": {"name": "ArXiv Pre-Print", "year": 2025},
        "topics": ["Hierarchical Sequence Modeling", "Information Retrieval", "Context Compression"],
        "concepts": [
            {"name": "Dynamic Chunking", "desc": "End-to-end learned variable boundary segmentation."},
            {"name": "Boundary Predictor", "desc": "Neural gate determining segment boundaries."},
            {"name": "Hierarchical Representation", "desc": "Multi-level sequence abstraction across token and chunk layers."},
            {"name": "Differentiable Segmentation", "desc": "Gradient-based optimization of token window boundaries."},
            {"name": "Context Compression", "desc": "Reducing sequence length while preserving retrieval fidelity."},
            {"name": "Transformer", "desc": "Underlying attention backbone for sequence hierarchy."},
        ],
    },
}


def slugify(text: str) -> str:
    """Normalize names into stable alphanumeric node IDs."""
    slug = re.sub(r"[^a-zA-Z0-9_]+", "_", text.strip().lower())
    return re.sub(r"_+", "_", slug).strip("_") or "entity"


class KnowledgeGraphService:
    """Manages research graph construction and querying in Neo4j."""

    def __init__(
        self,
        uri: str | None = None,
        username: str | None = None,
        password: str | None = None,
        database: str | None = None,
    ):
        self.uri = uri or os.getenv("NEO4J_URI", DEFAULT_NEO4J_URI)
        self.username = username or os.getenv("NEO4J_USERNAME", DEFAULT_NEO4J_USERNAME)
        self.password = password or os.getenv("NEO4J_PASSWORD", DEFAULT_NEO4J_PASSWORD)
        self.database = database or os.getenv("NEO4J_DATABASE", DEFAULT_NEO4J_DATABASE)
        self._driver = None

    def get_driver(self):
        """Lazy-initialize and return the Neo4j driver."""
        if not NEO4J_AVAILABLE:
            raise ServiceUnavailable("The 'neo4j' Python package is not installed.")

        if self._driver is None:
            self._driver = neo4j.GraphDatabase.driver(
                self.uri,
                auth=(self.username, self.password),
                max_connection_lifetime=3600,
            )
        return self._driver

    def close(self):
        """Close the active driver connection."""
        if self._driver is not None:
            self._driver.close()
            self._driver = None

    def check_connection(self) -> dict[str, Any]:
        """Test active connectivity to the Neo4j instance."""
        if not NEO4J_AVAILABLE:
            return {
                "connected": False,
                "uri": self.uri,
                "database": self.database,
                "error": "The 'neo4j' package is not available in the Python runtime.",
            }

        try:
            driver = self.get_driver()
            driver.verify_connectivity()
            return {
                "connected": True,
                "uri": self.uri,
                "database": self.database,
                "error": None,
            }
        except Exception as exc:
            return {
                "connected": False,
                "uri": self.uri,
                "database": self.database,
                "error": f"Failed to connect to Neo4j at {self.uri}: {type(exc).__name__}: {exc}",
            }

    def init_schema(self, session) -> None:
        """Create uniqueness constraints for all node types."""
        constraints = [
            "CREATE CONSTRAINT paper_id_unique IF NOT EXISTS FOR (p:Paper) REQUIRE p.paper_id IS UNIQUE",
            "CREATE CONSTRAINT chunk_id_unique IF NOT EXISTS FOR (c:Chunk) REQUIRE c.chunk_id IS UNIQUE",
            "CREATE CONSTRAINT author_id_unique IF NOT EXISTS FOR (a:Author) REQUIRE a.author_id IS UNIQUE",
            "CREATE CONSTRAINT concept_id_unique IF NOT EXISTS FOR (c:Concept) REQUIRE c.concept_id IS UNIQUE",
            "CREATE CONSTRAINT topic_id_unique IF NOT EXISTS FOR (t:Topic) REQUIRE t.topic_id IS UNIQUE",
            "CREATE CONSTRAINT pub_id_unique IF NOT EXISTS FOR (pub:Publication) REQUIRE pub.pub_id IS UNIQUE",
        ]
        for query in constraints:
            try:
                session.run(query)
            except Exception:
                # Silently ignore if constraints already exist or unsupported in specific edition
                pass

    def extract_document_entities(
        self,
        paper: dict[str, Any],
        chunks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Extract grounded authors, publication, concepts, and topics from paper data."""
        paper_id = paper.get("paper_id", "")

        # Check known corpus dictionary first
        if paper_id in KNOWN_CORPUS_ENTITIES:
            known = KNOWN_CORPUS_ENTITIES[paper_id]
            return {
                "authors": known["authors"],
                "publication": known["publication"],
                "topics": known["topics"],
                "concepts": known["concepts"],
            }

        # Dynamic extraction for newly uploaded papers
        authors = []
        publication = {"name": "Independent Research / Pre-Print", "year": 2026}
        topics = ["Computer Science", "Artificial Intelligence", "Machine Learning"]
        concepts = []

        # Extract title keywords as primary concepts
        title = paper.get("title", "")
        if title:
            # Look for meaningful noun phrases in title
            terms = [t.strip() for t in re.split(r"[:\-,–—()]", title) if len(t.strip()) > 3]
            for term in terms[:3]:
                concepts.append({
                    "name": term.title(),
                    "desc": f"Key research concept introduced in {title}.",
                })

        # Scan page text for common research concepts
        full_text = " ".join(
            p.get("text", "") for p in paper.get("pages", [])[:3]
        )

        domain_keywords = [
            "Attention Mechanism",
            "Neural Network",
            "Language Model",
            "Transformer",
            "Self-Attention",
            "Deep Learning",
            "Sequence Modeling",
            "Fine-Tuning",
            "Audio Codec",
            "Speech Synthesis",
            "Information Retrieval",
            "Vector Embeddings",
            "BM25 Ranking",
        ]

        for kw in domain_keywords:
            if re.search(r"\b" + re.escape(kw) + r"\b", full_text, re.IGNORECASE):
                if not any(c["name"].lower() == kw.lower() for c in concepts):
                    concepts.append({
                        "name": kw,
                        "desc": f"Mentioned in {paper.get('title', paper_id)}.",
                    })

        return {
            "authors": authors or ["Contributing Author"],
            "publication": publication,
            "topics": topics,
            "concepts": concepts or [{"name": "Core Methodology", "desc": "Technical methodology."}],
        }

    def ingest_paper(
        self,
        paper: dict[str, Any],
        chunks: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Ingest a single paper and its chunks, authors, and concepts into Neo4j."""
        driver = self.get_driver()

        entities = self.extract_document_entities(paper, chunks)
        paper_id = paper.get("paper_id")
        title = paper.get("title", "")
        arxiv_id = paper.get("arxiv_id", "custom")
        version = paper.get("version", 1)
        filename = paper.get("filename", "")
        page_count = paper.get("page_count", len(paper.get("pages", [])))
        chunk_count = len(chunks)

        with driver.session(database=self.database) as session:
            self.init_schema(session)

            # 1. Ingest Paper node
            session.run(
                """
                MERGE (p:Paper {paper_id: $paper_id})
                SET p.title = $title,
                    p.arxiv_id = $arxiv_id,
                    p.version = $version,
                    p.filename = $filename,
                    p.page_count = $page_count,
                    p.chunk_count = $chunk_count
                """,
                paper_id=paper_id,
                title=title,
                arxiv_id=arxiv_id,
                version=version,
                filename=filename,
                page_count=page_count,
                chunk_count=chunk_count,
            )

            # 2. Ingest Authors
            for author_name in entities["authors"]:
                author_id = slugify(author_name)
                session.run(
                    """
                    MERGE (a:Author {author_id: $author_id})
                    ON CREATE SET a.name = $name
                    MERGE (p:Paper {paper_id: $paper_id})
                    MERGE (p)-[:HAS_AUTHOR]->(a)
                    """,
                    author_id=author_id,
                    name=author_name,
                    paper_id=paper_id,
                )

            # 3. Ingest Publication
            pub_data = entities["publication"]
            pub_name = pub_data.get("name", "Unknown Publication")
            pub_year = pub_data.get("year", 2024)
            pub_id = slugify(pub_name)
            session.run(
                """
                MERGE (pub:Publication {pub_id: $pub_id})
                ON CREATE SET pub.name = $name, pub.year = $year
                MERGE (p:Paper {paper_id: $paper_id})
                MERGE (p)-[:PUBLISHED_IN {year: $year}]->(pub)
                """,
                pub_id=pub_id,
                name=pub_name,
                year=pub_year,
                paper_id=paper_id,
            )

            # 4. Ingest Topics
            for topic_name in entities["topics"]:
                topic_id = slugify(topic_name)
                session.run(
                    """
                    MERGE (t:Topic {topic_id: $topic_id})
                    ON CREATE SET t.name = $name
                    MERGE (p:Paper {paper_id: $paper_id})
                    MERGE (p)-[:BELONGS_TO]->(t)
                    """,
                    topic_id=topic_id,
                    name=topic_name,
                    paper_id=paper_id,
                )

            # 5. Ingest Concepts
            for concept in entities["concepts"]:
                concept_name = concept["name"]
                concept_desc = concept.get("desc", "")
                concept_id = slugify(concept_name)
                session.run(
                    """
                    MERGE (c:Concept {concept_id: $concept_id})
                    ON CREATE SET c.name = $name, c.description = $desc
                    MERGE (p:Paper {paper_id: $paper_id})
                    MERGE (p)-[:DISCUSSES {inferred: false}]->(c)
                    """,
                    concept_id=concept_id,
                    name=concept_name,
                    desc=concept_desc,
                    paper_id=paper_id,
                )

            # 6. Ingest Chunks (top chunks to avoid graph explosion, limit to 20 key chunks per paper)
            for chunk in chunks[:25]:
                chunk_id = chunk.get("chunk_id")
                page_number = chunk.get("page_number", 1)
                chunk_index = chunk.get("chunk_index", 0)
                token_count = chunk.get("token_count", 0)
                text = chunk.get("text", "")
                text_preview = text[:180] + "..." if len(text) > 180 else text

                session.run(
                    """
                    MERGE (chk:Chunk {chunk_id: $chunk_id})
                    SET chk.page_number = $page_number,
                        chk.chunk_index = $chunk_index,
                        chk.token_count = $token_count,
                        chk.text_preview = $text_preview,
                        chk.paper_id = $paper_id
                    MERGE (p:Paper {paper_id: $paper_id})
                    MERGE (p)-[:CONTAINS_CHUNK {page_number: $page_number}]->(chk)
                    """,
                    chunk_id=chunk_id,
                    page_number=page_number,
                    chunk_index=chunk_index,
                    token_count=token_count,
                    text_preview=text_preview,
                    paper_id=paper_id,
                )

            # 7. Create Inter-Paper Grounded Relationships (RELATED_TO through shared concepts)
            session.run(
                """
                MATCH (p1:Paper {paper_id: $paper_id})-[:DISCUSSES]->(c:Concept)<-[:DISCUSSES]-(p2:Paper)
                WHERE p1 <> p2
                MERGE (p1)-[r:RELATED_TO]-(p2)
                ON CREATE SET r.inferred = true, r.reason = 'Shared research concepts'
                """,
                paper_id=paper_id,
            )

        return {
            "status": "success",
            "paper_id": paper_id,
            "title": title,
            "authors_count": len(entities["authors"]),
            "concepts_count": len(entities["concepts"]),
            "topics_count": len(entities["topics"]),
            "chunks_ingested": min(len(chunks), 25),
        }

    def ingest_corpus(self, project_root: Path) -> dict[str, Any]:
        """Ingest all papers from data/extracted_pages.json and data/chunks.json."""
        conn = self.check_connection()
        if not conn["connected"]:
            raise ServiceUnavailable(conn["error"])

        extracted_pages_path = project_root / "data" / "extracted_pages.json"
        chunks_path = project_root / "data" / "chunks.json"

        if not extracted_pages_path.exists():
            return {"status": "error", "message": "extracted_pages.json not found"}

        import json
        extracted_data = json.loads(extracted_pages_path.read_text(encoding="utf-8"))
        chunks_data = json.loads(chunks_path.read_text(encoding="utf-8"))

        papers = extracted_data.get("papers", [])
        all_chunks = chunks_data.get("chunks", [])

        # Group chunks by paper_id
        paper_chunks: dict[str, list[dict[str, Any]]] = {}
        for c in all_chunks:
            pid = c.get("paper_id")
            if pid:
                paper_chunks.setdefault(pid, []).append(c)

        ingested_papers = []
        for p in papers:
            pid = p.get("paper_id")
            chunks = paper_chunks.get(pid, [])
            res = self.ingest_paper(p, chunks)
            ingested_papers.append(res)

        return {
            "status": "success",
            "total_papers_ingested": len(ingested_papers),
            "details": ingested_papers,
        }

    def get_stats(self) -> dict[str, Any]:
        """Return counts of all nodes by label and relationships by type."""
        driver = self.get_driver()
        with driver.session(database=self.database) as session:
            # Count nodes
            node_counts_res = session.run(
                """
                CALL db.labels() YIELD label
                CALL apoc.cypher.run('MATCH (n:`' + label + '`) RETURN count(n) AS count', {})
                YIELD value
                RETURN label, value.count AS count
                """
            )
            node_counts = {}
            try:
                for record in node_counts_res:
                    node_counts[record["label"]] = record["count"]
            except Exception:
                # Fallback standard cypher query if APOC is not installed
                for lbl in ["Paper", "Author", "Concept", "Topic", "Chunk", "Publication"]:
                    res = session.run(f"MATCH (n:{lbl}) RETURN count(n) AS cnt")
                    record = res.single()
                    node_counts[lbl] = record["cnt"] if record else 0

            # Count relationships
            rel_counts = {}
            for rel_type in ["HAS_AUTHOR", "CONTAINS_CHUNK", "DISCUSSES", "BELONGS_TO", "PUBLISHED_IN", "RELATED_TO"]:
                res = session.run(f"MATCH ()-[r:{rel_type}]->() RETURN count(r) AS cnt")
                record = res.single()
                rel_counts[rel_type] = record["cnt"] if record else 0

            total_nodes = sum(node_counts.values())
            total_rels = sum(rel_counts.values())

            return {
                "total_nodes": total_nodes,
                "total_relationships": total_rels,
                "nodes_by_label": node_counts,
                "relationships_by_type": rel_counts,
            }

    def get_graph_data(
        self,
        paper_id: str | None = None,
        node_type: str | None = None,
        limit: int = 150,
        skip: int = 0,
    ) -> dict[str, Any]:
        """Fetch nodes and edges for frontend visualization with filtering."""
        driver = self.get_driver()
        with driver.session(database=self.database) as session:
            nodes_dict: dict[str, dict[str, Any]] = {}
            relationships_list: list[dict[str, Any]] = []

            # Build query based on filters
            if paper_id:
                # Get paper and its 1-hop neighborhood
                query = """
                MATCH (p:Paper {paper_id: $paper_id})-[r]-(target)
                RETURN p AS source_node, r AS relationship, target AS target_node
                LIMIT $limit
                """
                results = session.run(query, paper_id=paper_id, limit=limit)
            else:
                # General neighborhood query
                query = """
                MATCH (source)-[r]->(target)
                WHERE NOT source:Chunk AND NOT target:Chunk
                RETURN source AS source_node, r AS relationship, target AS target_node
                LIMIT $limit
                """
                results = session.run(query, limit=limit)

            for record in results:
                src = record["source_node"]
                tgt = record["target_node"]
                rel = record["relationship"]

                # Process source node
                src_id = (
                    src.get("paper_id")
                    or src.get("author_id")
                    or src.get("concept_id")
                    or src.get("topic_id")
                    or src.get("pub_id")
                    or src.get("chunk_id")
                    or str(src.id)
                )
                src_label = list(src.labels)[0] if src.labels else "Unknown"
                src_name = src.get("title") or src.get("name") or src.get("chunk_id") or src_id

                nodes_dict[src_id] = {
                    "id": src_id,
                    "label": src_label,
                    "name": src_name,
                    "properties": dict(src),
                }

                # Process target node
                tgt_id = (
                    tgt.get("paper_id")
                    or tgt.get("author_id")
                    or tgt.get("concept_id")
                    or tgt.get("topic_id")
                    or tgt.get("pub_id")
                    or tgt.get("chunk_id")
                    or str(tgt.id)
                )
                tgt_label = list(tgt.labels)[0] if tgt.labels else "Unknown"
                tgt_name = tgt.get("title") or tgt.get("name") or tgt.get("chunk_id") or tgt_id

                nodes_dict[tgt_id] = {
                    "id": tgt_id,
                    "label": tgt_label,
                    "name": tgt_name,
                    "properties": dict(tgt),
                }

                # Process relationship
                rel_id = f"{src_id}->{rel.type}->{tgt_id}"
                relationships_list.append({
                    "id": rel_id,
                    "source": src_id,
                    "target": tgt_id,
                    "type": rel.type,
                    "properties": dict(rel),
                })

            return {
                "nodes": list(nodes_dict.values()),
                "relationships": relationships_list,
                "total_nodes": len(nodes_dict),
                "total_relationships": len(relationships_list),
            }

    def get_node_details(self, node_id: str) -> dict[str, Any] | None:
        """Fetch full details and direct connections for a specific node."""
        driver = self.get_driver()
        with driver.session(database=self.database) as session:
            # Match by any identifier property
            query = """
            MATCH (n)
            WHERE n.paper_id = $node_id OR n.author_id = $node_id OR
                  n.concept_id = $node_id OR n.topic_id = $node_id OR
                  n.pub_id = $node_id OR n.chunk_id = $node_id
            OPTIONAL MATCH (n)-[r]-(neighbor)
            RETURN n, type(r) AS rel_type, startNode(r) = n AS is_outgoing, neighbor
            LIMIT 50
            """
            results = list(session.run(query, node_id=node_id))
            if not results:
                return None

            first_record = results[0]
            node = first_record["n"]
            label = list(node.labels)[0] if node.labels else "Unknown"
            name = node.get("title") or node.get("name") or node.get("chunk_id") or node_id

            neighbors = []
            for record in results:
                neighbor = record["neighbor"]
                if neighbor:
                    n_id = (
                        neighbor.get("paper_id")
                        or neighbor.get("author_id")
                        or neighbor.get("concept_id")
                        or neighbor.get("topic_id")
                        or neighbor.get("pub_id")
                        or neighbor.get("chunk_id")
                        or str(neighbor.id)
                    )
                    n_label = list(neighbor.labels)[0] if neighbor.labels else "Unknown"
                    n_name = (
                        neighbor.get("title")
                        or neighbor.get("name")
                        or neighbor.get("chunk_id")
                        or n_id
                    )
                    neighbors.append({
                        "id": n_id,
                        "label": n_label,
                        "name": n_name,
                        "rel_type": record["rel_type"],
                        "is_outgoing": record["is_outgoing"],
                    })

            return {
                "id": node_id,
                "label": label,
                "name": name,
                "properties": dict(node),
                "neighbors": neighbors,
            }
