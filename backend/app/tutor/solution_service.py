# 새로 검증한 문제·풀이의 안내와 모델 호출 계획 반환
# 실수에서 유일해를 갖는 일원일차방정식의 검증 예시
# 호출 형식은 evaluate_reviewed_solution(problem, work, context_mode="compact")
# problem은 verification-problem-v1 형식으로 id·revision·equation·confirmed 전달
# 일차방정식의 variable은 영문 한 글자, domain은 real, profile은 linear-equation-v1
# work는 verification-work-v1 형식으로 problem_id·problem_revision·steps 전달
# steps는 id·text·state(active/deleted/uncertain)·confirmed를 포함한 최대 100줄
# 빈 풀이는 첫 힌트 요청으로 처리하고 입력 수정 시 이전 판정 없이 재검증
# 마지막 답이 맞아도 앞선 오류는 줄별 검증 결과에 보존
# 입력 지문은 변경 확인용이며 인증과 버전 관리는 상위 서버 담당
# 모델 문맥은 compact에서 요약, full에서 상세 근거 제공, 호출이 불필요하면 None
# 평가 정답은 문맥에서 제외하고 사진 인식·모델 실행·힌트 공개는 상위 서비스에 위임
# 입력 계약 위반은 ValueError, 미확인·미지원·버전 불일치는 결과 상태로 반환
# Python 3.12 이상에서 backend/tests 기준 핵심 검증 명령
# python3 -B -m unittest -q test_step_verifier test_input_binding test_service_feedback test_solution_service

from copy import deepcopy

from . import guided_feedback, step_verifier


def evaluate_reviewed_solution(
    problem: dict, work: dict, *, context_mode: str = "compact"
) -> dict:
    # 입력 사본으로 새 판정·오류 근거·고정 안내·호출 계획 동시 계산
    if context_mode not in ("compact", "full"):
        raise ValueError("context_mode는 compact 또는 full이어야 합니다.")

    problem_snapshot, work_snapshot = deepcopy((problem, work))
    result = step_verifier.verify(problem_snapshot, work_snapshot)
    evidence = guided_feedback.error_evidence(problem_snapshot, work_snapshot, result)
    feedback = guided_feedback.student_feedback(problem_snapshot, work_snapshot, result)
    model_route = guided_feedback.route(result)
    model_context = (
        guided_feedback.context(problem_snapshot, work_snapshot, result, context_mode)
        if model_route["model_required"] else None
    )
    return {
        "schema_version": "solution-evaluation-v1",
        "input_fingerprint": result["input_fingerprint"],
        "verification": result,
        "error_evidence": evidence,
        "student_feedback": feedback,
        "model_route": model_route,
        "model_context": model_context,
    }
