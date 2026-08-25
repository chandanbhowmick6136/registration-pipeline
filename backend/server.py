import os
import shutil
import tempfile
import asyncio
import io
import csv
import logging
from typing import Optional
from collections import defaultdict
import time
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

import config
import exporter
import main
from models import ProcessedRecord
import ollama

# Set up server-specific logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)
logger = logging.getLogger("server")

app = FastAPI(
    title="TGF Scanned Registration Form Processor API",
    description="Backend API serving the Ollama visual OCR and postal validation pipeline"
)

# Enable CORS for local React development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Adjust for production if needed
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Semaphore to control concurrency and protect local resources
sem = asyncio.Semaphore(1)

def record_to_csv_string(record: ProcessedRecord) -> str:
    """Helper to convert a single ProcessedRecord to a flattened CSV string."""
    flat_row = exporter.flatten_record(record)
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(flat_row.keys()))
    writer.writeheader()
    writer.writerow(flat_row)
    return output.getvalue()

# Simple in-memory rate limiting state
# Key: client IP (str), Value: List of timestamps (floats) of requests
request_history = defaultdict(list)

def is_rate_limited(client_ip: str) -> bool:
    """Checks if the client IP has exceeded the configured RPM limit."""
    now = time.time()
    # Keep only timestamps within the last 60 seconds
    timestamps = [t for t in request_history[client_ip] if now - t < 60]
    request_history[client_ip] = timestamps
    
    if len(timestamps) >= config.API_RATE_LIMIT_RPM:
        return True
    
    # Record the new request
    request_history[client_ip].append(now)
    return False

@app.post("/api/process")
async def process_form(
    request: Request,
    file: UploadFile = File(...),
    format: str = Form("json"),
    model: str = Form(config.OLLAMA_MODEL)
):
    """
    Uploads a form image or PDF, executes the visual pipeline, 
    and returns a JSON structure or a downloadable CSV stream.
    """
    # Rate Limiting check
    client_ip = request.client.host if request.client else "unknown"
    if is_rate_limited(client_ip):
        raise HTTPException(
            status_code=429,
            detail=f"Too many requests. Rate limit is {config.API_RATE_LIMIT_RPM} requests per minute."
        )

    ext = os.path.splitext(file.filename.lower())[1]
    if ext not in config.SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Supported formats: {list(config.SUPPORTED_EXTENSIONS)}"
        )

    # 1. Save uploaded file to a temporary file
    temp_dir = tempfile.gettempdir()
    temp_path = os.path.join(temp_dir, f"upload_{file.filename}")
    
    try:
        with open(temp_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
            
        logger.info(f"Received file: {file.filename}, processing using model: {model}...")
        
        # 2. Process using the pipeline
        record = await main.process_single_file(temp_path, sem, model)
        
        # 3. Clean up the temp file
        if os.path.exists(temp_path):
            os.remove(temp_path)
            
        # 4. Handle serialization format
        if format.lower() == "csv":
            csv_str = record_to_csv_string(record)
            return StreamingResponse(
                io.StringIO(csv_str),
                media_type="text/csv",
                headers={"Content-Disposition": f"attachment; filename=processed_record.csv"}
            )
        else:
            return record.model_dump()
            
    except Exception as e:
        # Cleanup on error
        if os.path.exists(temp_path):
            os.remove(temp_path)
        logger.error(f"Error handling request: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/models")
async def list_models():
    """Returns a list of local Ollama models (private) and cloud Gemini models (public)."""
    models_list = []
    
    # 1. Cloud models (Public)
    for model in config.SUPPORTED_GEMINI_MODELS:
        models_list.append({"name": model, "type": "public"})
        
    # 2. Local models (Private)
    try:
        # Use local client list API
        models_data = ollama.list()
        for m in models_data.models:
            # Avoid duplicating fallback if it matches
            if not any(item["name"] == m.model for item in models_list):
                models_list.append({"name": m.model, "type": "private"})
    except Exception as e:
        logger.error(f"Failed to fetch Ollama models: {e}")
        # Fallback with our default configuration model
        if not any(item["name"] == config.OLLAMA_MODEL for item in models_list):
            models_list.append({"name": config.OLLAMA_MODEL, "type": "private"})
            
    return {"models": models_list}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="127.0.0.1", port=8000, reload=True)
