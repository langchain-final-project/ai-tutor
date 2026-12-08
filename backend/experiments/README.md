# 하이브리드 OCR 및 유형분류 도구

`serve_qwen_beta.py`와 `qwen_beta/server.py`는 Qwen·OmniEdu 하이브리드 OCR 서버다.
실행 순서는 [qwen_beta/HYBRID_OCR.txt](qwen_beta/HYBRID_OCR.txt)를 참고한다.

`m1_shared_ocr/`, `run_m1_qlora.py`와 데이터 준비 도구는 두 구성 모델의 공통 학습·평가에 사용한다.
`qwen_beta/auto_*`는 기존 사용자 교정 데이터 추가 학습 관련 코드다. 서버 시작만으로 학습을 실행하지 않는다.
유형분류 검증 스크립트도 유지한다.

다른 OCR 방법·독립 중1 영역별 OCR·TikZ 도형 재생성 실험은
로컬 `backup/didgo-ocr-all-methods-20261204` 브랜치의 `0403f91e` 커밋에 보존했다.
모델과 실제 학습 결과가 있는 `.venv`는 삭제하지 않았다.
