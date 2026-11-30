# FCIT Guide 🎓

**A RAG-Based Multimodal AI Assistant for FCIT, University of the Punjab**

FCIT Guide helps prospective students, current students, faculty, and visitors get fast, accurate, source-cited answers about the **Faculty of Computing and Information Technology (FCIT)** — including BS/MPhil/PhD programs, curricula, fee structure, admission criteria, merit lists, scholarships, student societies, and faculty profiles — grounded in official university records.

---

## Key Features

- **Grounded RAG Answers:** Uses hybrid vector + keyword retrieval over **15,700+ chunks** from `pucit.edu.pk` so answers are backed by official pages and PDFs.
- **Source Citations:** Displays clickable source links and similarity scores under every response.
- **Multi-Turn Context Memory:** Remembers recent conversation turns so follow-up questions work naturally.
- **Bilingual Support:** Understands queries in both **English** and **Roman Urdu**.
- **Hallucination-Resistant:** Refuses politely when information is missing from the knowledge base instead of guessing.
- **Multimodal Ready:** Includes FastAPI endpoints for text (`/api/chat`), audio (`/api/audio`), and image (`/api/image`) queries.

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | React 18, Vite, Tailwind CSS, `react-markdown`, `lucide-react` |
| **Backend API** | Python 3.11, FastAPI, Uvicorn, Pydantic, `slowapi` |
| **LLM & Speech** | Groq API (`qwen/qwen3.8-27b` with `openai/gpt-oss-120b` & `openai/gpt-oss-20b` fallbacks), Groq Whisper |
| **Embeddings** | `sentence-transformers` (`all-MiniLM-L6-v2`, 384-dim) |
| **Vector Database** | Supabase PostgreSQL + `pgvector` (with local NumPy fallback index) |
| **Scraping & PDF Parsing** | `requests`, `beautifulsoup4`, `lxml`, `pymupdf`, `pdfplumber`, WordPress REST API + BFS crawler |
| **Version Control** | Git & GitHub (`main`, `dev`, `feature/*` branches) |

---

## Project Structure

```text
FCIT Guide/
├── backend/        # FastAPI RAG server, hybrid retriever, LLM service, & API routes
├── frontend/       # React + Vite + Tailwind CSS chat interface
├── ingestion/      # Full-site crawlers, HTML/PDF cleaners, chunker, embedder, & Supabase uploader
└── evaluation/     # Test dataset & RAG evaluation scripts
```

---

## Installation Steps

### Prerequisites
- **Python 3.11+**
- **Node.js 18+** & `npm`
- **Git**

### 1. Clone the Repository
```bash
git clone https://github.com/fatimamusharaf8/FCIT-Guide.git
cd "FCIT Guide"
```

### 2. Backend Setup
```bash
# Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux

# Install dependencies
pip install -r backend/requirements.txt
pip install -r ingestion/requirements.txt

# Configure environment variables
cp backend/.env.example backend/.env
# Open backend/.env and add your SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY, and GROQ_API_KEY
```

### 3. Frontend Setup
```bash
cd frontend
npm install
cd ..
```

---

## How to Run

Open **two terminals** from the project root (`FCIT Guide/`):

### Terminal 1 — Start the Backend Server
```bash
.venv\Scripts\activate
python -m uvicorn backend.app.main:app --reload --port 8000
```
API docs will be available at `http://127.0.0.1:8000/docs`.

### Terminal 2 — Start the Frontend App
```bash
cd frontend
npm run dev
```
Open **`http://localhost:5173`** in your browser.

### (Optional) Re-run Knowledge Base Ingestion
```bash
python ingestion/ingest_all_pages.py
python ingestion/crawl_full_site.py
python ingestion/ingest_all_pages.py --html-only
python ingestion/ingest_all_pdfs.py
```

---

## Knowledge Base Sources

- **https://pucit.edu.pk/** — Official FCIT website (pages, posts, faculty profiles, society pages, curricula, calendars, merit lists, and PDFs)
- **https://pu.edu.pk/** — University of the Punjab FCIT-related documents

---

## Git Workflow & Branching

- `main` — stable branch
- `dev` — active development and integration branch
- `feature/<name>` — feature and documentation branches merged into `dev`

---

## License

Final Year Project (BS Information Technology, Fall 2023–2027) — Faculty of Computing and Information Technology (FCIT), University of the Punjab, Lahore.
