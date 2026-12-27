# 로컬 llama.cpp 기반 문제 OCR. 모델 실행과 API 연결은 호출부에서 선택

from .images import Region
from .llama import Backend, OCRError
from .pipeline import OCRPipeline

__all__ = ["Backend", "OCRError", "OCRPipeline", "Region"]
