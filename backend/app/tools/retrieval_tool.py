"""A small, explicit tool interface for approved-corpus retrieval."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.pipeline.retrieval import RetrievalResult


class RetrievalToolError(Exception):
    """Raised when a retrieval tool call is invalid or unsupported."""


class SearchRetriever(Protocol):
    """The minimal retriever interface required by the tool."""

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
    ) -> list[RetrievalResult]:
        """Return ranked chunks for a query."""


RETRIEVAL_TOOL_DEFINITION: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "search_approved_papers",
        "description": (
            "Search the approved research corpus and return cited passages."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The research question or search query.",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Number of passages to return.",
                    "minimum": 1,
                    "maximum": 20,
                },
            },
            "required": ["query", "top_k"],
            "additionalProperties": False,
        },
    },
}


@dataclass(frozen=True)
class ToolResult:
    """The result of one callable retrieval tool invocation."""

    tool_name: str
    arguments: dict[str, Any]
    results: list[RetrievalResult]


class ApprovedCorpusSearchTool:
    """Invoke approved-corpus BM25 search through a named tool boundary."""

    name = "search_approved_papers"

    def invoke(
        self,
        *,
        query: str,
        top_k: int,
        retriever: SearchRetriever,
        approved_paper_ids: set[str],
    ) -> ToolResult:
        """Run one retrieval tool call and filter it to approved papers."""

        if not isinstance(query, str) or not query.strip():
            raise RetrievalToolError("query must be a non-empty string")

        if (
            not isinstance(top_k, int)
            or isinstance(top_k, bool)
            or top_k < 1
            or top_k > 20
        ):
            raise RetrievalToolError("top_k must be an integer from 1 to 20")

        if not approved_paper_ids:
            raise RetrievalToolError("approved_paper_ids must not be empty")

        retrieved = retriever.search(query.strip(), top_k=top_k)
        approved = [
            result
            for result in retrieved
            if result.paper_id in approved_paper_ids
        ]

        return ToolResult(
            tool_name=self.name,
            arguments={"query": query.strip(), "top_k": top_k},
            results=approved,
        )


class ToolRegistry:
    """Resolve named tools and invoke them with explicit arguments."""

    def __init__(self) -> None:
        self._tools = {
            ApprovedCorpusSearchTool.name: ApprovedCorpusSearchTool(),
        }

    @property
    def definitions(self) -> list[dict[str, Any]]:
        """Return OpenAI-style definitions for the registered tools."""

        return [RETRIEVAL_TOOL_DEFINITION]

    def invoke(self, name: str, arguments: dict[str, Any]) -> ToolResult:
        """Invoke a registered tool by name."""

        tool = self._tools.get(name)

        if tool is None:
            raise RetrievalToolError(f"Unknown tool: {name}")

        return tool.invoke(**arguments)
