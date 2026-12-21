import json
import mimetypes
import sys
from pathlib import Path

from dotenv import load_dotenv

from app.terra_client import read_visual


# 실행 위치에 관계없이 프로젝트 최상위 .env에서 설정 로드
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

image_path = Path(sys.argv[1])
mime_type = mimetypes.guess_type(image_path.name)[0] or ""

result = read_visual(
    image_path.read_bytes(),
    mime_type=mime_type,
    instruction=(
        "도형·그래프·표를 읽으세요. "
        "점 이름, 연결 관계, 각도·길이 표식, 축·눈금, "
        "표의 행·열 제목과 값을 기록하세요."
    ),
)

print(json.dumps(result, ensure_ascii=False, indent=2))