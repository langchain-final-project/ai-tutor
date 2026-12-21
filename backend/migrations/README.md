# 데이터베이스 마이그레이션

문항, 풀이 세션, 학습 이벤트의 스키마 변경 이력을 관리합니다. 두 DB에서 공유하는 변경은 SQLite와 PostgreSQL에서 각각 검증합니다.

[관리자 OCR 교정](admin_ocr_corrections.py)과 [학생 사진 저장](student_photo_r2.py)은 적용한 SQL의 체크섬을 기록합니다. 주석을 바꿔도 체크섬이 달라지므로 이미 적용한 SQL은 유지하고 변경 사항은 새 버전으로 추가합니다.
