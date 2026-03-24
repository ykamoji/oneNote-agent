import os

import tiktoken

from src.graph.graph_client import GraphClient
from src.indexer.vector_store import OneNoteVectorStore
from src.onenote.content_parser import OneNoteContentParser
from src.onenote.onenote_reader import OneNoteReader, PageMetadata

_MAX_PAGE_TOKENS = 6000
_ENCODING = tiktoken.get_encoding("cl100k_base")


def _truncate_to_token_limit(text: str, max_tokens: int = _MAX_PAGE_TOKENS) -> str:
    tokens = _ENCODING.encode(text)
    if len(tokens) <= max_tokens:
        return text
    truncated = _ENCODING.decode(tokens[:max_tokens])
    return truncated + "\n\n[Content truncated due to length]"


def _format_search_results(results) -> str:
    if not results:
        return "No relevant content found."
    parts = []
    for i, r in enumerate(results, 1):
        source = f"{r.page_title} | {r.section_name} | {r.notebook_name}"
        parts.append(f"[Result {i}] Source: {source}\nPage ID: {r.page_id}\n{r.text}\n")
    return "\n---\n".join(parts)


def _format_page_listing(pages: list[PageMetadata]) -> str:
    if not pages:
        return "No pages found."
    by_notebook: dict[str, dict[str, list]] = {}
    for p in pages:
        nb = by_notebook.setdefault(p.notebook_name, {})
        nb.setdefault(p.section_name, []).append(p.title)

    lines = []
    for notebook, sections in sorted(by_notebook.items()):
        lines.append(f"\nNotebook: {notebook}")
        for section, titles in sorted(sections.items()):
            lines.append(f"  Section: {section} ({len(titles)} pages)")
            for title in sorted(titles):
                lines.append(f"    - {title}")
    return "\n".join(lines)


def _format_graph_search_results(results: list) -> str:
    if not results:
        return "No pages found matching that keyword."
    lines = []
    for p in results:
        links = p.get("links", {})
        url = links.get("oneNoteWebUrl", {}).get("href", "")
        lines.append(f"- {p.get('title', 'Untitled')} (ID: {p['id']}){' | ' + url if url else ''}")
    return "\n".join(lines)


def create_tools(
    vector_store: OneNoteVectorStore,
    graph_client: GraphClient,
    reader: OneNoteReader,
    parser: OneNoteContentParser,
    all_pages: list[PageMetadata],
):
    from langchain_core.tools import tool

    top_k = int(os.getenv("TOP_K_RESULTS", "5"))

    @tool
    def search_onenote(query: str) -> str:
        """Search OneNote content semantically using the query.
        Use this when you need to find information about a topic across all notebooks.
        Returns relevant text excerpts with their source page titles and sections.
        Input: a natural language search query string."""
        results = vector_store.search(query, top_k=top_k)
        return _format_search_results(results)

    @tool
    def get_page_content(page_id: str) -> str:
        """Retrieve the full content of a specific OneNote page by its page ID.
        Use this when a search result references a page and you need complete details
        beyond the excerpt shown in search results.
        Input: the page_id string exactly as shown in search results."""
        try:
            html, metadata = reader.fetch_page_content(page_id, all_pages)
            text = parser.parse(html, metadata)
            if metadata:
                header = f"Page: {metadata.title}\nSection: {metadata.section_name}\nNotebook: {metadata.notebook_name}\n\n"
                text = header + text
            return _truncate_to_token_limit(text)
        except Exception as e:
            return f"Error fetching page content: {e}"

    @tool
    def list_sections() -> str:
        """List all OneNote notebooks, sections, and pages available.
        Use this to explore the structure of the user's notes when you need
        to know what topics, sections, or documents exist."""
        return _format_page_listing(all_pages)

    @tool
    def keyword_search_onenote(query: str) -> str:
        """Search OneNote using Microsoft Graph API's built-in keyword search.
        Use this as a fallback when semantic search returns no results,
        or when searching for exact names, dates, identifiers, or code snippets.
        Input: keyword search string (exact terms, names, dates, etc.)."""
        try:
            results = graph_client.search_pages(query)
            return _format_graph_search_results(results)
        except Exception as e:
            return f"Keyword search unavailable: {e}"

    return [search_onenote, get_page_content, list_sections, keyword_search_onenote]
