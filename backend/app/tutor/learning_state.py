# 학습자에게 보인 응답과 검증된 제출로 학습 결과 기록

HINT_ACTIONS = frozenset({"first_hint", "guide", "error_hint", "next_step", "scaffold", "check_understanding"})
WORK_CONFIRMATION_MESSAGE = "여기까지 맞아요. 풀이를 이어가 보세요."


def error_help_action(repeated):
    # 같은 오류의 반복 여부에 따른 공통 도움 수준
    return "scaffold" if repeated else "error_hint"


def initial_help_action(has_work):
    return "guide" if has_work else "first_hint"


def has_received_help(state):
    # 도움 여부 없이 힌트 횟수만 남은 구버전 상태와 호환
    return bool(state.get("assisted") or state.get("answer_revealed") or state.get("hint_count", 0))


def record_response(state, *, action, submitted_work, attempt_mode, previously_solved):
    # 최종 응답을 기준으로 답 공개·도움·독립 판정 동시 갱신
    if action == "answer":
        state.update(answer_revealed=True, assisted=True, help_level=3, needs_independent_check=True)
    elif action in HINT_ACTIONS:
        state["hint_count"] += 1
        state["assisted"] = True
        state["help_level"] = 2 if action == "scaffold" else 1
    state["max_help_level"] = max(state["max_help_level"], state["help_level"])  # 이후에 가벼운 힌트만 받아도 앞선 최대 도움 수준 유지

    assessment = attempt_mode in {"independent", "review"}
    # 도움 없이 직접 제출한 독립 풀이와 복습만 독립 성취로 인정
    independent = state["solved"] and submitted_work and assessment and not has_received_help(state)
    state["independent_verified"] = independent
    if state["solved"]:
        if submitted_work or not previously_solved:
            if independent:
                state["learning_status"] = "review_verified" if attempt_mode == "review" else "independent_verified"
            else:
                state["learning_status"] = "solved_with_help" if state["assisted"] else "solved_without_recorded_help"
        state["needs_independent_check"] = not independent
    else:
        state["learning_status"] = {
            "answer": "answer_viewed",
            "select_target": "needs_target_selection",
            "ask_confirmation": "needs_confirmation",
        }.get(action, "in_progress")
    return state
