from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter

from src.onenote.onenote_reader import PageMetadata


@dataclass
class TextChunk:
    text: str
    metadata: dict


class OneNoteChunker:
    def __init__(self, chunk_size: int = 800, chunk_overlap: int = 100):
        self._splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n## ", "\n### ", "\n#### ", "\n\n", "\n", " "],
            length_function=len,
        )

    def chunk_page(self, text: str, metadata: PageMetadata) -> list[TextChunk]:
        if not text.strip():
            return []

        # Prepend page context to every chunk so the embedding is topic-grounded
        context_prefix = f"Page: {metadata.title}\nSection: {metadata.section_name}\nNotebook: {metadata.notebook_name}\n\n"

        splits = self._splitter.split_text(text)
        chunks = []
        for i, split in enumerate(splits):
            chunk_text = context_prefix + split
            chunks.append(
                TextChunk(
                    text=chunk_text,
                    metadata={
                        "page_id": metadata.page_id,
                        "title": metadata.title,
                        "section_name": metadata.section_name,
                        "notebook_name": metadata.notebook_name,
                        "web_url": metadata.web_url,
                        "chunk_index": i,
                        "last_modified": metadata.last_modified,
                    },
                )
            )
        return chunks

    def chunk_all_pages(self, pages: list[tuple[str, PageMetadata]]) -> list[TextChunk]:
        all_chunks = []
        for text, metadata in pages:
            all_chunks.extend(self.chunk_page(text, metadata))
        return all_chunks
