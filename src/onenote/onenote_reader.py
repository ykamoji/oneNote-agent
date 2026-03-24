import os
import time
from dataclasses import dataclass

from src.graph.graph_client import GraphClient


@dataclass
class PageMetadata:
    page_id: str
    title: str
    section_name: str
    section_id: str
    notebook_name: str
    notebook_id: str
    last_modified: str
    web_url: str


class OneNoteReader:
    def __init__(self, graph_client: GraphClient):
        self._client = graph_client

    def discover_all_pages(
        self,
        notebook_name: str = None,
        section_name: str = None,
        progress_callback=None,
    ) -> list[PageMetadata]:
        all_pages = []
        notebooks = self._client.list_notebooks()

        if notebook_name:
            matched = [n for n in notebooks if n.get("displayName", "").lower() == notebook_name.lower()]
            if not matched:
                available = [n.get("displayName") for n in notebooks]
                raise ValueError(
                    f"Notebook '{notebook_name}' not found.\nAvailable notebooks: {available}"
                )
            notebooks = matched

        for notebook in notebooks:
            pages = self._traverse_notebook(notebook, progress_callback)
            all_pages.extend(pages)

        if section_name:
            filtered = [p for p in all_pages if p.section_name.lower() == section_name.lower()]
            if not filtered:
                available = sorted({p.section_name for p in all_pages})
                raise ValueError(
                    f"Section '{section_name}' not found.\nAvailable sections: {available}"
                )
            all_pages = filtered

        return all_pages

    def _traverse_notebook(self, notebook: dict, progress_callback=None) -> list[PageMetadata]:
        pages = []
        notebook_name = notebook.get("displayName", "Unknown Notebook")
        notebook_id = notebook["id"]

        # Top-level sections
        sections = self._client.list_sections(notebook_id)
        for section in sections:
            section_pages = self._pages_from_section(section, notebook_name, notebook_id)
            pages.extend(section_pages)
            if progress_callback:
                progress_callback(len(section_pages), section.get("displayName", ""))

        # Section groups (recursive)
        groups = self._client.list_section_groups(notebook_id)
        for group in groups:
            group_pages = self._traverse_section_group(group, notebook_name, notebook_id, progress_callback)
            pages.extend(group_pages)

        return pages

    def _traverse_section_group(
        self, group: dict, notebook_name: str, notebook_id: str, progress_callback=None
    ) -> list[PageMetadata]:
        pages = []
        group_id = group["id"]

        sections = self._client.list_sections_in_group(group_id)
        for section in sections:
            section_pages = self._pages_from_section(section, notebook_name, notebook_id)
            pages.extend(section_pages)
            if progress_callback:
                progress_callback(len(section_pages), section.get("displayName", ""))

        # Nested section groups
        nested_groups = self._client.list_section_groups_in_group(group_id)
        for nested in nested_groups:
            nested_pages = self._traverse_section_group(nested, notebook_name, notebook_id, progress_callback)
            pages.extend(nested_pages)

        return pages

    def _pages_from_section(self, section: dict, notebook_name: str, notebook_id: str) -> list[PageMetadata]:
        section_name = section.get("displayName", "Unknown Section")
        section_id = section["id"]

        raw_pages = self._client.list_pages(section_id)
        result = []
        for page in raw_pages:
            links = page.get("links", {})
            web_url = links.get("oneNoteWebUrl", {}).get("href", "") or links.get("oneNoteClientUrl", {}).get("href", "")
            result.append(
                PageMetadata(
                    page_id=page["id"],
                    title=page.get("title", "Untitled"),
                    section_name=section_name,
                    section_id=section_id,
                    notebook_name=notebook_name,
                    notebook_id=notebook_id,
                    last_modified=page.get("lastModifiedDateTime", ""),
                    web_url=web_url,
                )
            )
        return result

    def fetch_page_content(
        self,
        page_id: str,
        all_pages: list[PageMetadata] = None,
        cache_path: str = None,
        force_fetch: bool = False,
    ) -> tuple[str, PageMetadata | None, bool]:
        """Returns (html, metadata, from_cache)."""
        cached_file = os.path.join(cache_path, f"{page_id}.html") if cache_path else None

        if cached_file and not force_fetch and os.path.exists(cached_file):
            with open(cached_file, "r", encoding="utf-8") as f:
                html = f.read()
            from_cache = True
        else:
            html = self._client.get_page_content(page_id)
            if cached_file:
                os.makedirs(os.path.dirname(cached_file), exist_ok=True)
                with open(cached_file, "w", encoding="utf-8") as f:
                    f.write(html)
            time.sleep(0.05)  # polite delay on actual API calls only
            from_cache = False

        metadata = None
        if all_pages:
            metadata = next((p for p in all_pages if p.page_id == page_id), None)
        return html, metadata, from_cache

    def get_summary(self, pages: list[PageMetadata]) -> dict:
        notebooks = {p.notebook_name for p in pages}
        sections = {p.section_name for p in pages}
        return {
            "notebooks": len(notebooks),
            "sections": len(sections),
            "pages": len(pages),
            "notebook_names": sorted(notebooks),
        }
