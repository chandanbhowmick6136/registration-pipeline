import os

# Ollama Settings
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5vl:7b")
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "4096"))


# Pincode API Settings
PINCODE_API_URL = "https://api.postalpincode.in/pincode/"
CACHE_DB_PATH = os.path.join(os.path.dirname(__file__), "pincode_cache.db")

# Pipeline Settings
DEFAULT_CONCURRENCY = 4
FUZZY_MATCH_THRESHOLD = 0.70  # Threshold (0-1) below which address validation triggers manual review

# Supported Formats
SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
SUPPORTED_EXTENSIONS = SUPPORTED_IMAGE_EXTENSIONS | {".pdf"}
