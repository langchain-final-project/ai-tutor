# 팀 공통 백엔드 이미지
# API와 기본 검증을 같은 Python 환경에서 실행

FROM python:3.12-slim

WORKDIR /app/backend

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# 슬림 이미지에서 Paddle과 OpenCV의 CPU 모듈을 불러올 때 필요한 라이브러리
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# 저장소 루트 기준 backend/와 data/의 상대 경로 유지
COPY backend /app/backend
COPY data /app/data
RUN python -m pip install --no-cache-dir ".[test]" -r requirements-api.txt

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
