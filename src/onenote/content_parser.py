import re

from bs4 import BeautifulSoup, Tag

from src.onenote.onenote_reader import PageMetadata


class OneNoteContentParser:

    def parse(self, html: str, metadata: PageMetadata = None) -> str:
        soup = BeautifulSoup(html, "lxml")

        # Remove script and style elements
        for tag in soup(["script", "style", "head"]):
            tag.decompose()

        text = self._extract_text_with_structure(soup)
        text = self._clean_whitespace(text)
        return text

    def _extract_text_with_structure(self, soup: BeautifulSoup) -> str:
        parts = []
        body = soup.find("body") or soup

        for element in body.descendants:
            if not isinstance(element, Tag):
                continue

            tag = element.name.lower() if element.name else ""

            if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
                level = int(tag[1])
                text = element.get_text(separator=" ", strip=True)
                if text:
                    parts.append(f"\n{'#' * level} {text}\n")

            elif tag == "p":
                text = self._element_text(element)
                if text:
                    parts.append(text + "\n")

            elif tag == "table":
                parts.append(self._table_to_text(element) + "\n")

            elif tag == "ul":
                parts.append(self._list_to_text(element, ordered=False) + "\n")

            elif tag == "ol":
                parts.append(self._list_to_text(element, ordered=True) + "\n")

            elif tag == "img":
                alt = element.get("alt", "").strip()
                placeholder = f"[Image: {alt}]" if alt else "[Image]"
                parts.append(placeholder + "\n")

            elif tag == "hr":
                parts.append("\n---\n")

        return "\n".join(parts)

    def _element_text(self, element: Tag) -> str:
        texts = []
        for child in element.children:
            if isinstance(child, Tag):
                if child.name == "a":
                    href = child.get("href", "")
                    link_text = child.get_text(strip=True)
                    if href and link_text:
                        texts.append(f"{link_text} ({href})")
                    elif link_text:
                        texts.append(link_text)
                elif child.name == "img":
                    alt = child.get("alt", "").strip()
                    texts.append(f"[Image: {alt}]" if alt else "[Image]")
                else:
                    texts.append(child.get_text(separator=" ", strip=True))
            else:
                text = str(child).strip()
                if text:
                    texts.append(text)
        return " ".join(t for t in texts if t)

    def _table_to_text(self, table: Tag) -> str:
        rows = []
        for row in table.find_all("tr"):
            cells = []
            for cell in row.find_all(["td", "th"]):
                cells.append(cell.get_text(separator=" ", strip=True))
            if cells:
                rows.append(" | ".join(cells))
        return "\n".join(rows)

    def _list_to_text(self, list_tag: Tag, ordered: bool) -> str:
        items = []
        for i, li in enumerate(list_tag.find_all("li", recursive=False), start=1):
            text = li.get_text(separator=" ", strip=True)
            if text:
                prefix = f"{i}." if ordered else "-"
                items.append(f"{prefix} {text}")
        return "\n".join(items)

    def _clean_whitespace(self, text: str) -> str:
        # Collapse 3+ consecutive newlines to 2
        text = re.sub(r"\n{3,}", "\n\n", text)
        # Strip trailing spaces from each line
        lines = [line.rstrip() for line in text.split("\n")]
        return "\n".join(lines).strip()
