# Scanned Registration Form Processing Dashboard & Pipeline

A production-grade web dashboard and modular backend pipeline that processes scanned handwritten Hindi, Marathi, and English registration forms. It translates/transliterates names and address details to English, extracts structured data using a local Ollama multimodal LLM (`qwen2.5vl:7b`), validates postal addresses against the India Post API (with a local SQLite cache), and exports results in JSON or CSV.

---

## Project Structure

```
registration-pipeline/
├── backend/                  # FastAPI Web Server & Pipeline Core
│   ├── config.py             # Configuration (URLs, models, thresholds)
│   ├── models.py             # Strictly-typed Pydantic v2 schemas
│   ├── extractor.py          # Vision OCR, translation & Ollama caller
│   ├── validator.py          # Address validation & SQLite caching
│   ├── exporter.py           # Serialization, flattening & flagging logic
│   ├── main.py               # CLI entrypoint and concurrency runner
│   ├── server.py             # FastAPI App server
│   ├── requirements.txt      # Python dependencies
│   ├── verify_pipeline.py    # Unit tests
│   ├── pincode_cache.db      # SQLite cache (auto-created on first run)
│   └── Dockerfile            # Backend Docker container build
│
├── frontend/                 # React Frontend (Vite)
│   ├── src/                  # App components, styles, visualizers
│   ├── nginx.conf            # Nginx proxy config
│   └── Dockerfile            # Frontend compilation and server build
│
├── docker-compose.yml        # Multi-container orchestration stack
└── README.md                 # Setup and usage guide (this file)
```

---

## 🐳 Quickstart: Run with Docker Compose (Recommended)

The easiest way to run the entire stack (React UI + FastAPI Backend) is using Docker Compose.

### Prerequisites
1. Ensure [Docker Desktop](https://www.docker.com/products/docker-desktop/) is installed and running.
2. Ensure [Ollama](https://ollama.com/) is running locally on your host machine and you have pulled the model:
   ```bash
   ollama pull qwen2.5vl:7b
   ```

### Step 1: Spin up the Containers
Navigate to the root directory and run:
```bash
docker compose up --build -d
```
This builds the Node/React frontend and Python/FastAPI backend, starts Nginx to reverse proxy API requests, and links them together.

### Step 2: Open the Dashboard
Open your browser and navigate to:
```
http://localhost:3000
```
You can now drag and drop form images/PDFs directly into the web dashboard to process them. Any API calls to `/api/` will be handled internally and routed to the backend container, which communicates with the host machine's Ollama instance.

---

## 💻 Local Manual Installation & Setup

If you prefer to run the servers locally without Docker:

### Prerequisites
- Python 3.11 or later
- Node.js 18 or later
- Local Ollama running with `qwen2.5vl:7b` pulled.

### Step 1: Set up the Backend
1. Create and activate a virtual environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```
2. Install Python dependencies:
   ```bash
   pip install --upgrade pip
   pip install -r backend/requirements.txt
   ```
3. Start the FastAPI server:
   ```bash
   python backend/server.py
   ```
   The backend will be running on `http://127.0.0.1:8000`.

### Step 2: Set up the Frontend
1. Navigate to the frontend directory:
   ```bash
   cd frontend
   ```
2. Install Node packages:
   ```bash
   npm install
   ```
3. Start the Vite React development server:
   ```bash
   npm run dev
   ```
   The frontend will be running on `http://localhost:5173/`.

---

## 🖥️ Local CLI Usage

The pipeline exposes a command line interface in `backend/main.py`.

### Options Reference
*   `-i`, `--input` (required): Path to a single image file (`.png`, `.jpg`, `.jpeg`), a PDF, or a folder containing multiple files.
*   `-f`, `--format` (`json` or `csv`, default: `json`): Output file format.
*   `-o`, `--output` (optional): Destination path or folder.
*   `-c`, `--concurrency` (integer, default: `4`): Number of parallel async workers to run.
*   `-m`, `--model` (string, default: `qwen2.5vl:7b`): Override the Ollama model.
*   `-v`, `--verbose` (flag): Enables detailed debug logs.

### Usage Example:
```bash
.venv/bin/python backend/main.py --input ./forms/form_001.jpg --format json --output ./results/form_001.json
```
