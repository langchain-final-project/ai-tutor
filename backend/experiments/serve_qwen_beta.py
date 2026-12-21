# 학습 없이 로컬 체크포인트로 Qwen OCR 서버 실행
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")
from qwen_beta.server import main

if __name__ == "__main__":
    main()
