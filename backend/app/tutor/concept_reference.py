"""Look up one definition from the existing concept bank, never example answers."""

from functools import lru_cache
import os
from pathlib import Path
import re

from scripts.lookup_problem_concepts import DEFAULT_CONCEPTS


# Short mathematical terms that appear in rules but have no standalone card.
_TERMS = {
    '기약분수': '기약분수는 분자와 분모의 최대공약수가 1인 분수예요. 더 이상 약분할 수 없어요.',
    '변화량': '변화량은 나중 값에서 처음 값을 뺀 값이에요. 이동 거리와 달리 줄어들면 음수가 돼요.',
    '증가량': '증가량은 나중 값에서 처음 값을 뺀 차이예요. 함숫값이 줄면 증가량은 음수예요.',
    '밑넓이': '밑넓이는 입체도형의 밑면 하나의 넓이예요. 먼저 밑면이 어떤 모양인지 확인해 보세요.',
    '빗변': '직각삼각형에서 직각의 맞은편 변이에요. 세 변 중 가장 길어요.',
}

# Worked analogies are independent of a particular exercise and its numbers.
# Use these only for a simple rephrasing of a definition already requested.
_CHANGE = '온도계의 눈금을 떠올려 보세요. 처음보다 내려갔다면 나중 값이 더 작으므로 나중 값에서 처음 값을 뺀 변화량은 음수예요.'
_ANALOGIES = {
    '제곱근': '정사각형의 넓이는 한 변의 길이를 두 번 곱한 값이에요. 그 넓이의 양의 제곱근은 한 변의 길이이고, 부호를 바꾼 수도 제곱하면 같은 넓이가 돼요.',
    '변화량': _CHANGE,
    '증가량': _CHANGE,
    '기약분수': '분자와 분모를 같은 수로 나눠도 분수의 값은 그대로예요. 둘을 함께 나눌 수 있는 1보다 큰 자연수가 없으면 더 이상 약분할 수 없어요.',
    '밑넓이': '입체도형을 밑면이 아래로 오도록 종이에 세우고 테두리를 따라 그려 보세요. 선 안쪽을 색칠한 부분의 넓이가 밑넓이예요.',
    '대각선': '다각형의 한 꼭짓점에서 바로 옆 꼭짓점으로 선을 이으면 이미 있는 변이에요. 이웃하지 않은 꼭짓점으로 건너가면 그 선분이 대각선이에요.',
    '인수분해': '직사각형 두 개의 높이가 같으면 두 넓이의 합을 공통 높이와 두 폭의 합의 곱으로 쓸 수 있어요. 이렇게 합을 곱으로 바꾸는 게 인수분해예요.',
    '기울기': '경사로에서 오른쪽으로 한 칸 갈 때 높이가 얼마나 변하는지 생각해 보세요. 일차함수는 어디서 시작해도 이 변화량이 같아요.',
    '빗변': '직각을 이루는 두 변에 표시해 보세요. 표시하지 않은 한 변이 직각과 마주 보는 빗변이에요.',
    '대변': '삼각형의 한 꼭짓점에 손가락을 대 보세요. 손가락에 닿는 두 변을 제외한 맞은편 변이 그 각의 대변이에요.',
    '외심': '외접원의 중심에서 세 꼭짓점까지 선을 그으면 모두 같은 원의 반지름이에요. 그래서 외심에서 세 꼭짓점까지의 거리가 같아요.',
    '내심': '내접원의 중심에서 삼각형의 세 변에 수선을 내려 보세요. 각각 접점까지의 반지름이라서 내심에서 세 변까지의 거리가 같아요.',
}


@lru_cache(maxsize=4)
def _definitions(root):
    # Share the catalog cache without loading the practice catalog at session startup.
    from .learning_catalog import _concept_index
    _, cards, _, _ = _concept_index(root)
    index = {}
    for _, card in cards.values():
        title, definition = card['title'], card.get('definition', '')
        if not definition or len(definition) > 150 or re.search(r'예를 들어|예시|정답', definition):
            continue
        # Only use a named definition or an exact card heading. A partial title
        # can refer to a completely different property of the same object.
        terms = re.findall(r'([가-힣]{2,}?)(?:이라고 한|이라 한|라고 한|라 한|이다[.]|이고[ ,]|이며[ ,])', definition)
        for term in terms:
            if term in title:
                index.setdefault(term, set()).add(definition)
        if re.fullmatch(r'[가-힣]{2,}', title):
            index.setdefault(title, set()).add(definition)
    ambiguous = {'경우', '그림', '종류', '요소', '소수', '거리', '실수', '꼭짓점'}
    return {term: next(iter(values)) for term, values in index.items() if len(values) == 1 and term not in ambiguous}


def _term(question):
    match = re.search(r'([가-힣]{2,}?)(?:이란|란|의?\s*(?:뜻|정의)|[이가은는]\s*(?:무슨 뜻|뭐|무엇|어느))', question)
    return match[1] if match else None


def concept_reference(question, history):
    """Prefer no reference over guessing a concept from a related word."""
    if re.search(r'그게|그건|그 부분|방금|더 쉽게|다시 설명', question) and history and '뜻' not in question:
        question = history[-1].get('student_text') or question
    term = _term(question)
    if not term:
        return None
    if term in _TERMS:
        return _TERMS[term]
    if term == '대변' and re.search('삼각형|삼각비', question):
        return '삼각형에서 한 각과 마주 보는 변을 그 각의 대변이라고 해요.'
    try:
        root = Path(os.getenv('DIDGO_CONCEPT_BANK_DIR', str(DEFAULT_CONCEPTS))).resolve()
        return _definitions(root).get(term)
    except (OSError, KeyError, TypeError, ValueError):
        return None


def definition_only(question):
    """Use a single definition only when the student requests exactly that."""
    if not re.fullmatch(r'[가-힣 ]{2,40}(?:(?:이란|란|의 뜻은|의 정의는|의 뜻이)\s*(?:뭐예요|무엇인가요|뭔가요)'
                        r'|[이가]\s*무슨 뜻인가요|[은는]\s*어느 변인가요|의 뜻을 알려줄 수 있나요)[?？.]?', question.strip()):
        return None
    return concept_reference(question, [])


def asks_to_rephrase(question):
    """Only a request to revisit the previous explanation, with no new topic."""
    compact = ''.join(question.split())
    if not re.search(r'왜|쉽게|예시|예를|이해|어려|다시', compact):
        return False
    return not re.sub(r'그게|그건|그부분|방금|설명[을이]?|왜|그래요|어려워요|이해가?안돼요?|조금|더|좀|다시|'
                      r'쉽게|풀어|해|주세요|줘요?|예시[를도]?|예를|들어|[.?!？]', '', compact)


def simpler_example(question, history):
    """Never use an old topic to answer a new question or a specific calculation."""
    if not history or not asks_to_rephrase(question):
        return None
    previous = history[-1].get('student_text') or ''
    term = _term(previous)
    if term and concept_reference(previous, []) == history[-1].get('message'):
        return _ANALOGIES.get(term)
    return None
