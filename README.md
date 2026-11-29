# FCIT Guide 🎓

**A RAG-Based Multimodal AI Chatbot for FCIT, University of the Punjab**

FCIT Guide lets students, prospective students, faculty, and visitors ask questions about FCIT departments, programs, admissions, fees, regulations, and more — and receive accurate, source-cited answers grounded in official university information.

---

## Features

- **Text, Audio & Image input** — type, speak, or photograph your question
- **RAG-grounded answers** — every answer is sourced from official FCIT/PU pages
- **Source citations** — always shows the original URL
- **Roman Urdu support** — ask in English or Roman Urdu
- **Anonymous chat history** — no signup required; optional Google login to persist across devices
- **Hallucination-resistant** — refuses to answer if information isn't in the knowledge base

---

## Project Structure

```
FCIT Guide/
├── ingestion/      # Knowledge base crawling, cleaning, chunking & embedding pipeline
├── backend/        # FastAPI RAG server
└── frontend/       # React + Vite chat interface
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Frontend | React 18 + Vite + Tailwind CSS |
| Backend | Python 3.11 + FastAPI + Uvicorn |
| Database | Supabase PostgreSQL + pgvector |
| Auth | Supabase Auth (anonymous + Google OAuth) |
| Embeddings | sentence-transformers `all-MiniLM-L6-v2` |
| LLM | Groq (`llama-3.3-70b-versatile`) |
| Speech-to-Text | Groq Whisper |
| OCR | PaddleOCR |
| Web Scraping | Requests + BeautifulSoup + WP REST API |

---

## Setup

### Prerequisites
- Python 3.11
- Node 18+
- Git

### 1. Backend / Ingestion

```bash
# activate virtual environment (already created)
.venv\Scripts\activate        # Windows
source .venv/bin/activate     # Unix

# install ingestion deps
cd ingestion
pip install -r requirements.txt

# install backend deps
cd ../backend
pip install -r requirements.txt

# copy env template
cp backend/.env.example backend/.env
# → fill in GROQ_API_KEY, SUPABASE_URL, etc.
```

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

### 3. Run ingestion pipeline

```bash
# Full-site WordPress + BFS crawl + PDF ingestion
python ingestion/ingest_all_pages.py
python ingestion/crawl_full_site.py
python ingestion/ingest_all_pages.py --html-only
python ingestion/ingest_all_pdfs.py
```

### 4. Run backend server

```bash
cd backend
uvicorn app.main:app --reload
```

---

## Git Workflow & Branching

- `main` — stable, production-ready releases
- `dev` — active integration and development branch
- `feature/<name>` — isolated feature and documentation branches merged into `dev`

---

## Environment Variables

See [`backend/.env.example`](backend/.env.example) for all required variables.

---

## Knowledge Base Sources

- **https://pucit.edu.pk/** — Primary FCIT website (WordPress CMS)
- **https://pu.edu.pk/** — University of the Punjab website (FCIT-related pages only)

---

## License

Academic project — University of the Punjab, FCIT.
