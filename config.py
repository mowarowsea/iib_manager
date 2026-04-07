import os
from dotenv import load_dotenv

# Load .env file
load_dotenv()

# IIB Database Path
IIB_DB_PATH = os.getenv("IIB_DB_PATH", "")

# Directory where moved images will be saved
SAVE_DIR = os.getenv("SAVE_DIR", "")

# Directory list to scan (Comma-separated)
_scan_dirs_raw = os.getenv("SCAN_DIRS", "")
ALL_SCAN_DIRS = [d.strip() for d in _scan_dirs_raw.split(",") if d.strip()]

# Base data directory for static file mapping
BASE_DATA_DIR = os.getenv("BASE_DATA_DIR", "")

# Web interface port
PORT = int(os.getenv("PORT", 8002))

# Virtual Environment Path
VENV_PATH = os.getenv("VENV_PATH", "")

# Create SAVE_DIR if it doesn't exist
if SAVE_DIR:
    os.makedirs(SAVE_DIR, exist_ok=True)
