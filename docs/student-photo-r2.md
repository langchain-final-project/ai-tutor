# 학생 사진 R2 저장

Neon 학생 DB와 함께 사용한다. 저장소 루트 `.env`에 다음 값을 넣는다.
실제 키를 Git이나 프런트엔드 환경 변수에 넣지 않는다.

```dotenv
NEON_DATABASE_URL=
DIDGO_STUDENT_R2_ENDPOINT=
DIDGO_STUDENT_R2_BUCKET=
DIDGO_STUDENT_R2_ACCESS_KEY_ID=
DIDGO_STUDENT_R2_SECRET_ACCESS_KEY=
```

버킷은 비공개로 유지하고 해당 버킷의 Object Read & Write 토큰을 사용한다.
백엔드는 Cloudflare의 S3 호환 API와 boto3(region `auto`)로 접근한다.
공식 연결 예시: https://developers.cloudflare.com/r2/examples/aws/boto3/

```powershell
docker compose -f compose.yaml -f compose.solution-flow.yaml up -d --build --wait
```

Compose가 `.env`의 설정을 API 컨테이너에 전달한다. Python으로 직접 실행할 때는
동일한 환경 변수를 별도로 전달해야 한다. Python API가 `.env`를 자동 로드하지는 않는다.

네 값이 모두 없으면 기존 DB 사진 저장을 유지한다. 일부만 있으면 잘못된 설정으로
시작을 중단한다. R2 저장은 PostgreSQL 학생 DB에서 지원한다.
API 시작 시 버전 관리되는 추가 마이그레이션으로 사진 위치 열을 만든다.
기존 DB 원본과 회원·제출·풀이·문제은행 데이터는 변경하지 않는다.

새 문제 사진은 R2에 원본을 저장하고 Neon의 uploaded_problems에는
버킷·객체 키·바이트 수·SHA-256·파일 정보를 저장한다. image_content는 NULL이다.
기존 DB 사진은 기존 바이트를 그대로 읽는다. 기존 사진 전체를 R2로 옮기지는 않는다.
일시적인 풀이 인식 사진은 기존 설계대로 저장하지 않는다.

사진 조회 URL과 업로드 응답 형식은 유지한다. 서버가 회원 소유권을 확인한 후
원본을 읽으므로 공개 URL이나 키는 브라우저에 노출하지 않는다. 회전·영역 선택·OCR도
같은 읽기 경로를 사용한다. 원격 다운로드는 DB 트랜잭션 밖에서 수행하고 크기와
SHA-256을 검증한다. 저장소 오류는 사진 API에서 503으로 반환한다.

업로드 성공 뒤 DB 커밋 실패나 응답 유실이 있으면 참조되지 않는 객체가 남을 수 있다.
커밋 성공 여부가 불확실할 때 유효한 사진을 삭제하지 않도록 즉시 원격 삭제하지 않는다.
객체 정리는 Neon의 r2_key와 대조하는 별도 운영 작업이 필요하다. 기존 사진의 버킷을
바꾸려면 객체 및 메타데이터를 함께 이전해야 한다. R2 설정을 지우면 R2 사진은 읽을 수 없다.

검증: `tests/test_student_photo_r2.py`와 `tests/test_neon_storage.py`.
PostgreSQL 통합 테스트는 DIDGO_TEST_POSTGRES_URL의 localhost 전용
didgo_neon_test* DB만 허용한다. 운영 Neon 주소를 테스트 변수에 넣지 않는다.
