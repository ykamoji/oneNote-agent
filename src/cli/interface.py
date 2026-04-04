import json
import os
import sys

from src.agent.agent_graph import AgentSession, create_agent
from src.agent.tools import create_tools
from src.auth.graph_auth import get_access_token, AuthenticationError
from src.graph.graph_client import GraphClient
from src.indexer.chunker import OneNoteChunker
from src.indexer.vector_store import OneNoteVectorStore
from src.onenote.content_parser import OneNoteContentParser
from dataclasses import asdict
from src.onenote.onenote_reader import OneNoteReader, PageMetadata

HELP_TEXT = """
Available commands:
  /reindex   Rebuild the search index from current OneNote content
  /clear     Clear conversation history
  /list      List all sections and pages in the indexed notebook
  /help      Show this help message
  /quit      Exit the application

Startup flags:
  --force-fetch   Ignore local page cache and re-fetch all content from Graph API
  --fetch-graph   Connect to Graph API to discover new pages (offline cache used by default)
"""

BANNER = """
╔══════════════════════════════════════════════╗
║          OneNote Agent — Powered by Gemini   ║
╚══════════════════════════════════════════════╝
"""


def run_cli():
    print(BANNER)

    force_fetch = "--force-fetch" in sys.argv
    fetch_graph = "--fetch-graph" in sys.argv
    if force_fetch:
        print("Mode: --force-fetch enabled (ignoring local page cache)\n")
    if fetch_graph:
        print("Mode: --fetch-graph enabled (querying Graph API for new pages)\n")
    else:
        print("Mode: Offline discovery (using cached metadata if available)\n")

    if not os.getenv("ONENOTE_ACCESS_TOKEN"):
        print("ERROR: ONENOTE_ACCESS_TOKEN is not set.")
        print("Copy .env.example to .env and add your Microsoft Graph access token.")
        sys.exit(1)
    if not os.getenv("GOOGLE_API_KEY"):
        print("ERROR: GOOGLE_API_KEY is not set.")
        print("Copy .env.example to .env and add your Google API key.")
        sys.exit(1)

    try:
        session, reader, vector_store, all_pages = _bootstrap(force_fetch=force_fetch, fetch_graph=fetch_graph)
    except AuthenticationError as e:
        print(f"\nAuthentication error: {e}")
        sys.exit(1)
    except ValueError as e:
        print(f"\nConfiguration error: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\nStartup error: {e}")
        raise

    _repl_loop(session, reader, vector_store, all_pages, force_fetch=force_fetch)


def _bootstrap(force_fetch: bool = False, fetch_graph: bool = False):
    store_path = os.getenv("VECTOR_STORE_PATH", "./data/vector_store")
    chunk_size = int(os.getenv("CHUNK_SIZE", "800"))
    chunk_overlap = int(os.getenv("CHUNK_OVERLAP", "100"))
    notebook_name = os.getenv("ONENOTE_NOTEBOOK_NAME") or None
    section_name = os.getenv("ONENOTE_SECTION_NAME") or None
    cache_path = os.getenv("PAGE_CACHE_PATH", "./cache/pages")

    # 1. Validate token
    print("Verifying Microsoft Graph access token...")
    get_access_token()
    print("Token found.")

    # 2. Wire up Graph client
    graph_client = GraphClient(token_provider=get_access_token)

    # 3. Set up OneNote components
    reader = OneNoteReader(graph_client)
    parser = OneNoteContentParser()
    chunker = OneNoteChunker(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    vector_store = OneNoteVectorStore(store_path=store_path)

    # 4. Load or build index
    print("\nLoading OneNote index...")
    if vector_store.is_built():
        vector_store.load()
        stats = vector_store.get_stats()
        print(f"Index loaded: {stats['total_chunks']} chunks | Last built: {stats.get('last_built', 'unknown')}")
        metadata_cache_file = os.path.join(cache_path, "metadata.json")
        loaded_from_cache = False
        all_pages = []

        if not fetch_graph and os.path.exists(metadata_cache_file):
            print("Loading discovered pages from local cache...")
            with open(metadata_cache_file, "r", encoding="utf-8") as f:
                cached_data = json.load(f)
                all_pages = [PageMetadata(**item) for item in cached_data]
            loaded_from_cache = True
        elif not os.path.exists(metadata_cache_file):
            print("No local metadata cache found. Will connect to Graph API...")

        if not loaded_from_cache:
            print("Discovering pages for metadata...")
            all_pages = reader.discover_all_pages(notebook_name=notebook_name, section_name=section_name)
            os.makedirs(cache_path, exist_ok=True)
            with open(metadata_cache_file, "w", encoding="utf-8") as f:
                json.dump([asdict(p) for p in all_pages], f, indent=2)

        summary = reader.get_summary(all_pages)
        print(f"Scope: {_scope_label(notebook_name, section_name)} — {summary['notebooks']} notebook(s), {summary['sections']} section(s), {summary['pages']} page(s)")
    else:
        print(f"No index found. Indexing {_scope_label(notebook_name, section_name)} (this may take a few minutes)...")
        all_pages = _build_index(reader, parser, chunker, vector_store, notebook_name, section_name, cache_path, force_fetch)

    # 5. Create agent
    tools = create_tools(vector_store, graph_client, reader, parser, all_pages)
    agent = create_agent(tools)
    session = AgentSession(agent)

    print("\nReady! Ask me anything about your notes.")
    print("Type /help for available commands.\n")
    print("─" * 50)

    return session, reader, vector_store, all_pages


def _build_index(
    reader: OneNoteReader,
    parser: OneNoteContentParser,
    chunker: OneNoteChunker,
    vector_store: OneNoteVectorStore,
    notebook_name: str = None,
    section_name: str = None,
    cache_path: str = None,
    force_fetch: bool = False,
) -> list[PageMetadata]:
    pages_with_content = []
    cached_count = 0
    fetched_count = 0

    print("Discovering pages...")
    all_pages = reader.discover_all_pages(notebook_name=notebook_name, section_name=section_name)
    
    if cache_path:
        os.makedirs(cache_path, exist_ok=True)
        with open(os.path.join(cache_path, "metadata.json"), "w", encoding="utf-8") as f:
            json.dump([asdict(p) for p in all_pages], f, indent=2)
            
    summary = reader.get_summary(all_pages)
    print(f"Scope: {_scope_label(notebook_name, section_name)} — {summary['notebooks']} notebook(s), {summary['sections']} section(s), {summary['pages']} page(s)")
    print(f"Fetching content for {summary['pages']} pages...")

    for i, page_meta in enumerate(all_pages, 1):
        try:
            html, _, from_cache = reader.fetch_page_content(
                page_meta.page_id,
                all_pages,
                cache_path=cache_path,
                force_fetch=force_fetch,
            )
            source = "[cached]" if from_cache else "[fetched]"
            if from_cache:
                cached_count += 1
            else:
                fetched_count += 1
            text = parser.parse(html, page_meta)
            if text.strip():
                pages_with_content.append((text, page_meta))
            print(f"  [{i}/{summary['pages']}] {source} {page_meta.title[:45]}", end="\r")
        except Exception as e:
            print(f"\n  Warning: Could not fetch '{page_meta.title}': {e}")

    print(f"\nContent ready: {fetched_count} fetched from API, {cached_count} loaded from cache.")
    print("Chunking and embedding...")

    chunks = chunker.chunk_all_pages(pages_with_content)
    vector_store.build(chunks)

    return all_pages


def _scope_label(notebook_name: str, section_name: str) -> str:
    parts = []
    if notebook_name:
        parts.append(f"notebook='{notebook_name}'")
    if section_name:
        parts.append(f"section='{section_name}'")
    return ", ".join(parts) if parts else "all notebooks"


def _repl_loop(
    session: AgentSession,
    reader: OneNoteReader,
    vector_store: OneNoteVectorStore,
    all_pages: list[PageMetadata],
    force_fetch: bool = False,
):
    parser = OneNoteContentParser()
    chunker = OneNoteChunker(
        chunk_size=int(os.getenv("CHUNK_SIZE", "800")),
        chunk_overlap=int(os.getenv("CHUNK_OVERLAP", "100")),
    )
    notebook_name = os.getenv("ONENOTE_NOTEBOOK_NAME") or None
    section_name = os.getenv("ONENOTE_SECTION_NAME") or None
    cache_path = os.getenv("PAGE_CACHE_PATH", "./cache/pages")

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue

        if user_input.lower() in ("/quit", "/exit", "/q"):
            print("Goodbye!")
            break

        elif user_input.lower() == "/help":
            print(HELP_TEXT)

        elif user_input.lower() == "/clear":
            session.clear_history()
            print("Conversation history cleared.")

        elif user_input.lower() == "/list":
            from src.agent.tools import _format_page_listing
            print(_format_page_listing(all_pages))

        elif user_input.lower() == "/reindex":
            print("Rebuilding index from current OneNote content...")
            all_pages = _build_index(reader, parser, chunker, vector_store, notebook_name, section_name, cache_path, force_fetch)
            from src.agent.tools import create_tools
            from src.agent.agent_graph import create_agent
            tools = create_tools(vector_store, reader._client, reader, parser, all_pages)
            agent = create_agent(tools)
            history = session._message_history
            session = AgentSession(agent)
            session._message_history = history
            print("Index rebuilt. Ready to answer questions.")

        else:
            print("Agent: ", end="", flush=True)
            try:
                answer = session.query(user_input)
                print(answer)
            except Exception as e:
                print(f"\nError: {e}")

        print()
