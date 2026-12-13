"""Keep the tutor's wording subordinate to the current mathematical evidence."""

import re


_NO_ERROR = re.compile(
    r'(?:틀린(?:부분|줄|곳|점)|오류|오답|실수|문제)(?:이|가|은|는)?(?:전혀)?없|'
    r'틀리(?:지|진)않|잘못(?:된|한)(?:부분|점|곳)(?:이|은)?없')
_ERROR = re.compile(
    r'틀렸(?:어|습|네|다)|틀린(?:줄|부분)(?:은|이)|잘못(?:했|됐|되었)|'
    r'오답(?:이|입)|(?:오류|실수)(?:가|를|이)?(?:있|발생|났|생겼|했|하셨|입니다|예요)|'
    r'(?:맞|옳|정확하)지않|(?:잘못된|틀린)(?:풀이|계산|식)(?:이야|입니다|이에요)|'
    r'계산(?:이|을)?틀렸|(?:풀이|답|계산|식)이?잘못됐')
_APPROVAL = re.compile(
    r'맞(?:아요|습니다|았어요|았네요|네요|다[.!]|는풀이)|옳(?:아요|습니다)|'
    r'(?:정확|완벽)(?:해요|합니다|했어요)|잘(?:풀었|했)(?:어요|네요|습니다)|'
    r'(?<!오)정답(?:이에요|입니다)|올바른(?:풀이|계산|답|식)(?:입니다|이에요|이야)|'
    r'(?:맞았어|잘했어|정확해|옳아|맞아)(?:[.!]|$)|맞는데요')


def contradicts_judgement(message: str, judgement: str) -> bool:
    """Protect both directions without classifying a student's question as a verdict."""
    compact = re.sub(r'\s+', '', message)
    if judgement == 'correct':
        return bool(_ERROR.search(_NO_ERROR.sub('', compact)))
    if judgement == 'incorrect':
        return bool(_APPROVAL.search(compact) or _NO_ERROR.search(compact))
    return False


def verified_notice(verification):
    """A replaced response communicates status only and consumes no help attempt."""
    if verification['judgement'] == 'incorrect':
        return '확인한 풀이에서 처음 틀린 줄을 표시했어요. 그 줄을 다시 살펴보세요.'
    if verification.get('completion') == 'complete':
        return '풀이와 최종 답이 맞아요. 어느 줄의 원리가 궁금한지 짚어 줄래요?'
    return '적은 줄까지는 맞아요. 어느 줄의 원리나 계산이 궁금한지 짚어 줄래요?'
