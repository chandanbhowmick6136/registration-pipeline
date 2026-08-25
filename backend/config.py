import os

# Ollama Settings
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5vl:7b")
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "4096"))

# Gemini Cloud API Settings
_env_key = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_API_KEY = _env_key if _env_key else "[GEMNI_API_KEY]"
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
SUPPORTED_GEMINI_MODELS = ["gemini-3.6-flash", "gemini-3.7-flash", "gemini-2.5-pro"]


# Pincode API Settings
PINCODE_API_URL = "https://api.postalpincode.in/pincode/"
CACHE_DB_PATH = os.path.join(os.path.dirname(__file__), "pincode_cache.db")

# Pipeline Settings
DEFAULT_CONCURRENCY = 4
FUZZY_MATCH_THRESHOLD = 0.70  # Threshold (0-1) below which address validation triggers manual review

# Supported Formats
SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
SUPPORTED_EXTENSIONS = SUPPORTED_IMAGE_EXTENSIONS | {".pdf"}

# Rate Limiting & Guardrails
API_RATE_LIMIT_RPM = int(os.getenv("API_RATE_LIMIT_RPM", "15"))  # Max requests per minute per IP
PDF_MAX_PAGES = int(os.getenv("PDF_MAX_PAGES", "10"))            # Max allowed pages in a PDF document
