"""Serve Qwen OCR with a local checkpoint; no training is started."""
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
from qwen_beta.server import main

if __name__ == "__main__":
    main()
