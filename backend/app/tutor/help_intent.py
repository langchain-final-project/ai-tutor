"""힌트 요청에서 학생이 묻는 부분을 고른다. 정오 판정에는 사용하지 않는다."""

import re


_ERROR = re.compile(r'틀[렸린리려]|잘못|오답|오류|실수(?:했|한|하|인)|어디.{0,8}고쳐|맞(?:나|아|는지|죠|을까)')
_REASON = re.compile(r'왜|이유|어째서|무슨원리|어떻게(?:이렇게|그렇게)?(?:되|돼|나와|나오|바뀌)')
_DIRECTION = re.compile(r'어디서?부터|무엇부터|뭐부터|다음|먼저|시작|접근|풀이방향|어떻게(?:풀|하|해|구|찾|적용|활용)|풀이(?:법|방법)')
_REQUEST = re.compile(
    r'[?？]|왜|이유|어떻게|무엇|궁금|(?:어느|어떤)\s+.+모르겠|'
    r'(?:이해가?\s*안\s*(?:돼|되)|(?:더\s*)?쉽게|천천히)\s*(?:요)?[.!。]?\s*$|'
    r'(?:나요|까요|(?:설명해|알려|가르쳐|보여|예를?들어|예시를?들어)\s*(?:줘요?|주세요|줄래요?))\s*[.!。]?\s*$'
)
_SIMPLER = re.compile(r'모르겠|어려워|어렵|막혔|헷갈|쉽게|천천히|쉬운|예시|이해가?안')

QUESTION_GUIDE = {
    'concept': '묻는 개념의 뜻을 쉬운 말로 풀고 문제 조건에 연결하세요.',
    'reasoning': '질문한 변형이나 계산이 가능한 이유를 성립 조건과 함께 설명하세요.',
    'direction': '지금 쓸 조건과 이어서 할 한 가지 행동을 연결하세요.',
    'error': '학생이 틀렸다는 전제를 그대로 받아들이지 마세요. 현재 판정 범위만 설명하세요.',
}


def question_kind(text: str) -> str:
    """잘못된 줄을 묻는 '왜 틀렸나요'는 일반적인 계산 이유보다 우선한다."""
    question = ''.join(text.split())
    if _ERROR.search(question):
        return 'error'
    if _REASON.search(question):
        return 'reasoning'
    if _DIRECTION.search(question):
        return 'direction'
    return 'concept'


def explicit_help_request(text: str) -> bool:
    return bool(_REQUEST.search(text))


def asks_only_for_answer(text: str) -> bool:
    """힌트 안에서 답만 요구해도 답 보기로 전환하지 않는다."""
    question = ''.join(text.split())
    return bool(re.search(r'(?<!오)(?:정답|답)(?:을|만|이|은)?(?:바로|그냥)?(?:알려|말해|보여|뭐|얼마)', question)
                and not re.search(r'왜|이유|설명|어떻게|맞는|틀린|말고|말아|않|하지마|지마', question))


def needs_simpler_help(text: str) -> bool:
    return bool(_SIMPLER.search(''.join(text.split())))
