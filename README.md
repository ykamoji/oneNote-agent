# OneNote AI Agent

An intelligent, interactive CLI agent that connects to your Microsoft OneNote notebooks, builds a local search index, and answers natural language questions about your notes using Retrieval-Augmented Generation (RAG) powered by Gemini and LangGraph.

## What Solution This Gives

Navigating and searching through massive OneNote notebooks for specific context, character traits, or historical notes can be tedious. This agent solves that by turning your OneNote notebooks into an interactive, conversational AI system. 

Instead of doing keyword searches, you can simply ask *"Who is David?"* or *"What did I write about project X?"* The agent instantly sifts through your locally vector-indexed notes, retrieves the exact relevant excerpts, and uses Google's Gemini models to synthesize a human-readable, highly accurate answer.

## High-Level Tech Stack

*   **Language:** Python 3.11+
*   **Orchestration & Agent:** LangChain & LangGraph
*   **Vector Database:** FAISS CPU (Local)
*   **Embeddings:** HuggingFace `sentence-transformers` (`Qwen/Qwen3-Embedding-0.6B`)
*   **Large Language Model (LLM):** Google Gemini (`gemini-2.5-flash` or newer)
*   **Source APIs:** Microsoft Graph API (OneNote integration)

## High-Level Architectural Flow

1.  **Ingestion Phase**: The agent securely authenticates with the Microsoft Graph API to pull formatting and content from specified OneNote Notebooks and Sections.
2.  **Vectorization**: Content is parsed from HTML into clean text, chunked into smaller semantic pieces, converted into vector embeddings locally on your machine (using HuggingFace models), and stored in a local FAISS index.
3.  **Reasoning Loop**: When you submit a prompt, a LangGraph-powered ReAct (Reasoning and Acting) agent receives the query. It uses special "tools" to retrieve the most semantically relevant chunks from the FAISS vector database.
4.  **Response Generation**: The Gemini model processes the retrieved local chunks and synthesizes an accurate contextual response.

## Deep-Dive Architectural Details

*   **GraphClient & Auth Module (`src/graph`)**: Responsible for managing OAuth tokens and REST API pagination to fetch list of notebooks, sections, and raw HTML page data from Microsoft Graph.
*   **Document Reader & Parser (`src/onenote`)**: Recursively discovers notebooks, groups, sections, and pages. It parses complex OneNote HTML payload, stripping unnecessary markup while maintaining structural coherence. It incorporates a smart local cache (`cache/pages/metadata.json` and `.html` files) to eliminate redundant API calls allowing offline restarts.
*   **Vector Store & Chunker (`src/indexer`)**: 
    *   **Chunker**: Uses sliding windows (e.g. 800 characters, 100 overlap) to partition large note pages to ensure embedding dimensions aren't exceeded and semantic context isn't lost. 
    *   **Vector Store**: Runs entirely locally using `HuggingFaceEmbeddings` (cached in `.model_cache/`). It maps text to vectors and uses `langchain_community.vectorstores.FAISS` to execute hyper-fast local similarity searches. 
*   **Agent Graph (`src/agent`)**: Uses LangGraph's `create_react_agent` implementation. A core LLM dynamically decides whether to query the vector database, ask the OneNote parser for newly fetched content, or output a synthesized terminal answer to the user.
*   **CLI Interface (`src/cli`)**: An interactive REPL (Read-Eval-Print Loop) built on standard Python `sys.argv` and `input()`. Handles application bootstrapping, manages indexing statuses, and relays user history to the agent session.

## Local Setup & Installation

### 1. Prerequisites
Ensure you have `python` (>= 3.11) and `pip` installed. Using a `conda` environment is highly recommended.

```bash
conda create -n oneNote python=3.11
conda activate oneNote
```

### 2. Clone and Install Dependencies
```bash
git clone <your-repo-link>
cd oneNote-agent
pip install -r requirements.txt
```

### 3. Environment Configuration
Create a `.env` file at the root of the repository (you can copy `.env.example` if it exists).

```env
# Microsoft Graph Access Token (Ensure Note.Read.All permissions)
ONENOTE_ACCESS_TOKEN=your_ms_graph_token...

# Google Gemini API Key
GOOGLE_API_KEY=your_gemini_api_key...
GEMINI_MODEL=gemini-2.5-flash

# Filter Scope (Optional but Recommended)
ONENOTE_NOTEBOOK_NAME=Trash
ONENOTE_SECTION_NAME="Book 5"
```
*(You can obtain the `ONENOTE_ACCESS_TOKEN` using the Microsoft Graph Explorer tool for local testing).*

### 4. Running the Agent

Start the application by running the main entry point:
```bash
python main.py
```

**Startup Behavior:**
* By default, the application will attempt to use your offline local caches and vector stores resulting in very fast startup times.
* *First Run:* It will download the Qwen HuggingFace embedding weights (~1.2 GB) automatically to the local `.model_cache/` folder and begin iterating over your Graph content to build a FAISS database.
* To explicitly force checking Microsoft Graph for new pages on boot, add the flag:
  `python main.py --fetch-graph`
* To clear everything and rebuild the entire index from scratch:
  `python main.py --force-fetch`

### Interactive Commands
Inside the loaded CLI REPL, you can utilize built-in slash commands:
* `/help` : Provides a list of runtime commands.
* `/list` : Reveals all pages currently mapped in your FAISS database.
* `/clear`: Clear the short-term conversation context for a clean slate.
* `/reindex`: Triggers the document embedder to completely rebuild the index during runtime. 
* `/quit` : Exit the REPL.
