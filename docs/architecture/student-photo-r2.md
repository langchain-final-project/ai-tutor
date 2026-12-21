# 학생 사진의 비공개 R2 저장

[Neon 학생 저장소](neon-student-storage.md) · [학생 API 실행](../setup/README.md) · [사진 저장 코드](../../backend/app/student_photo_r2.py)

PostgreSQL 학생 DB와 R2를 함께 사용하면 새 문제 사진의 원본은 비공개 버킷에, 위치와 검증 정보는 DB에 저장합니다. 기존 DB 사진은 원래 위치에서 계속 읽습니다.

## 백엔드 설정

저장소 루트의 `.env`에 아래 값을 설정합니다. 실제 키와 접속 주소는 Git, 프런트엔드 환경 변수, 공개 링크에 넣지 않습니다.

```dotenv
NEON_DATABASE_URL=
DIDGO_STUDENT_R2_ENDPOINT=
DIDGO_STUDENT_R2_BUCKET=
DIDGO_STUDENT_R2_ACCESS_KEY_ID=
DIDGO_STUDENT_R2_SECRET_ACCESS_KEY=
```

- `NEON_DATABASE_URL`에는 PostgreSQL 연결 주소를 지정합니다. SQLite 학생 DB에서는 R2를 사용할 수 없습니다.
- `DIDGO_STUDENT_R2_ENDPOINT`에는 `https://<계정 ID>.r2.cloudflarestorage.com` 형식의 S3 API 주소를 입력합니다. 계정 ID는 32자리 16진수이며 경로에 버킷 이름을 붙이지 않습니다.
- 버킷은 비공개로 유지하고 해당 버킷의 객체 읽기·쓰기 권한만 부여한 키를 사용합니다. 서버는 [boto3의 S3 호환 클라이언트](https://developers.cloudflare.com/r2/examples/aws/boto3/)를 `region_name="auto"`로 설정합니다.
- R2 설정 네 값을 모두 비우면 사진을 DB에 저장합니다. 일부만 설정하면 시작을 중단합니다.

## 실행 방식

`compose.solution-flow.yaml`과 `compose.release.yaml`은 저장소 루트의 `.env`에서 설정을 받아 API 컨테이너에 전달합니다. 로컬 실행은 아래 구성을 사용하며, 팀 릴리스는 [팀 OCR 실행 안내](../setup/OCR_TEAM_SETUP.md)를 따릅니다.

```bash
docker compose -f compose.yaml -f compose.solution-flow.yaml up -d --build --wait
```

[Python 실행 스크립트](../../backend/scripts/run_student_api.py)는 루트 `.env`를 읽습니다. `uvicorn app.student_api:app`을 직접 실행하는 경우에는 해당 프로세스에 환경 변수를 전달합니다.

## 저장과 조회

학생 API 시작 시 [사진 위치 마이그레이션](../../backend/migrations/student_photo_r2.py)이 필요한 열을 추가합니다. 기존 사진을 일괄 이동하지 않습니다.

| 단계 | 처리 내용 |
| --- | --- |
| 업로드 | 새 문제 사진을 `student-photos/` 아래 임의 키로 저장하고 기존 객체 덮어쓰기 방지 |
| DB 저장 | `uploaded_problems`에 파일 정보, `r2_bucket`, `r2_key`, `r2_byte_count`, `image_sha256` 기록. R2 원본의 `image_content`는 `NULL` |
| 열람 | 학생 소유권 또는 관리자 권한 확인 후 DB 트랜잭션 밖에서 다운로드. DB에 직접 저장한 사진은 `image_content` 사용 |
| 검증 | 저장한 버킷, 바이트 수, SHA-256 대조. 저장소에서 사진을 읽지 못하면 사진 API가 503 반환 |

사진 조회 주소와 업로드 응답 형식은 저장 위치와 무관합니다. 회전·영역 선택·OCR도 같은 원본 조회 경로를 사용하며 브라우저에 공개 URL이나 인증 키를 보내지 않습니다. 일시적인 풀이 인식 사진은 저장 대상에서 제외합니다.

## 장애와 복구

업로드 성공 후 DB 저장에 실패하거나 응답이 끊기면 참조가 없는 객체가 생길 수 있습니다. 커밋 결과가 불분명한 상태에서 원격 객체를 즉시 삭제하지 않습니다. 정리 전에는 Neon의 버킷과 `r2_key`를 대조합니다.

버킷 변경 시 원본 객체와 DB 위치 정보를 함께 이전합니다. R2 설정을 지우면 기존 R2 사진을 읽을 수 없으므로 먼저 이전한 사진의 조회와 무결성을 확인합니다.

## 검증

[사진 저장 테스트](../../backend/tests/test_student_photo_r2.py)는 모의 저장소로 업로드와 조회, 버킷 구분, 무결성 검사, 인증 정보 보호를 확인합니다.

```bash
python -m pytest -q backend/tests/test_student_photo_r2.py
```

실제 PostgreSQL을 사용하는 검사는 [격리된 테스트 DB 준비 절차](neon-student-storage.md#격리된-postgresql-검증)를 따릅니다.
