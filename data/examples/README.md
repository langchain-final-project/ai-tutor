# 도형 문제 인식 예시

[개발 기록](../../docs/DEVELOPMENT.md) · [문제은행 구성](../../docs/architecture/DATABASE.md) · [문제 패키지 형식](../../docs/features/WEB_PROBLEM_PACKAGE.md)

접은 종이의 넓이를 구하는 문제입니다. 그림 속 중점과 직각 표시를 해석한 결과를 본문과 분리해 두면, 학생이 각 조건을 원본과 대조할 수 있습니다.

[![직사각형 ABCD의 일부를 선분 BM을 따라 접은 모습](problem-packages/similarity-004-with-conditions/figure-1.png)](problem-packages/similarity-004-with-conditions/figure-1.png)

[인식 결과 JSON 열기](problem-packages/similarity-004-with-conditions/problem.json)

| 필드 | 확인할 내용 |
| --- | --- |
| `problem_text` | 문제에 명시된 조건과 구하려는 값 |
| `visual_conditions` | 그림에서 추출한 조건 후보와 대응하는 이미지 |
| `visuals` | 상대 경로와 이미지 무결성을 확인할 SHA-256 |

이 예시의 검토 상태는 `needs_review`입니다. 학생이 확인하기 전에는 그림에서 추출한 조건을 풀이의 전제로 사용하지 않습니다.

자동 생성한 결과는 저장소 루트의 `outputs/`에 보관합니다. 문항과 이미지를 외부에 공유할 때는 원본의 이용 조건을 확인하세요.
