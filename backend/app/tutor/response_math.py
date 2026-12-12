"""Read mathematical claims from generated tutor output for exact checks and disclosure rules."""

import re

from . import guided_feedback, step_verifier


def output_notation(message):
    value = message.translate(str.maketrans({"−": "-", "＝": "=", "×": "*", "÷": "/"}))
    value = re.sub(r"\\(?:left|right|displaystyle|textstyle)\b", "", value)
    for old, new in ((r"\times", "*"), (r"\cdot", "*"), (r"\div", "/")):
        value = value.replace(old, new)
    # 중첩 분수도 횟수를 제한해 처리하며 알 수 없는 LaTeX는 검증 완료로 취급하지 않는다.
    for _ in range(12):
        converted = re.sub(r"\\(?:dfrac|tfrac|frac)\s*\{([^{}]+)\}\s*\{([^{}]+)\}", r"((\1)/(\2))", value)
        if converted == value:
            break
        value = converted
    value = re.sub(r"\\boxed\s*\{([^{}]+)\}", r"\1", value)
    value = re.sub(r"\\[()\[\]]|[$`]", "", value)
    # "w=-7/5 (또는 -1.4)"를 연쇄 등식으로 읽어 괄호 안의 값까지 정확히 검산한다.
    return re.sub(
        r"(=[0-9()+*/. \t-]{1,128})\([ \t]*또는[ \t]*([+-]?(?:\d+(?:\.\d+)?|\.\d+))[ \t]*\)"
        r"(?=[ \t]*(?:[가-힣,.!?。\n]|$))",
        r"\1=\2", value,
    )


def preliminary_question(text):
    """해를 모르는 상태에서는 계산 결론 없이 접근을 묻는 한 문장만 보여 준다."""
    return (re.fullmatch(r'[^\n.!?。！？\d①-⑳%=<>≤≥≈≠]+[?？]', text.strip()) is not None
            and not re.search(r'정답|최종\s*답|분의\s*[영공일이삼사오육칠팔구십백천만]', text))


_GIVEN_CONDITION = re.compile(
    r"(?<![A-Za-z0-9_+*/=.^-])(?P<name>[A-Za-z])\s*=\s*"
    r"(?P<number>[+\-]?\s*(?:[\d.]+(?:\s*/\s*[\d.]+)?|\([\d.()+/\s-]+\)))"
    r"(?=\s*\)?\s*(?:일\s*때|인\s*경우|에서))"
)
_OUTPUT_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_NUMERIC_CONCLUSION = re.compile(
    r"(?:정답|최종\s*답|답은|답이|답\s*[:=])|"
    r"[은는]\s*[+\-]?\s*\d+(?:\.\d+)?\s*(?:[A-Za-z°²³]+\s*)?"
    r"(?:입니다|이에요|예요|이죠|죠|인데|이다)"
)
_EXACT_OUTPUT_VALUE = r"[+-]?[ \t]*(?:\d|\(|\.\d)[0-9()+*/. \t-]*"
_OUTPUT_SENTENCE = re.compile(r"(?<=[.!?。！？])(?=\s|$)|(?<=\n)")
_SUBSTITUTION_CLAIM = re.compile(
    r"(?P<side>좌변\s*과\s*우변|양변|양쪽|좌변|우변|왼쪽|오른쪽)"
    r"(?:\s*(?:의\s*)?값)?(?:은|는|이|가|도)?\s*(?:(?:모두|각각|역시)\s*)?[:=：]?\s*"
    rf"(?P<first>{_EXACT_OUTPUT_VALUE}(?:=\s*{_EXACT_OUTPUT_VALUE})*)"
    rf"(?:\s*(?:과|와|,)\s*(?P<second>{_EXACT_OUTPUT_VALUE}))?"
    r"(?=\s*(?:입니다|이에요|예요|이다|이고|이며|이므로|이어서|인\s*것을|[이가]\s*(?:돼요|됩니다|되고)|로\s*(?:같|일치)|[.!?,;。\n]|$))"
)
_SCALE_STEP = re.compile(
    r"(?:양변|양쪽|등식의\s*두\s*변)(?:의\s*(?:모든|각)\s*항)?(?:에|을)?\s*\(?"
    r"(?P<marked>[*/])?\s*(?P<number>[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:/\d+)?)\)?\s*"
    r"(?:으로|로|을|를)?\s*(?P<operation>곱|나누|나눠|배)?"
)
_SCALE_EFFECT = re.compile(
    r"(?:소수점?|분모|분수\s*계수|분수)(?:이|가|을|를|은|는|도)?\s*"
    r"(?:(?:모두|전부|완전히|다)\s*)?"
    r"(?:(?:없애|없어지|없어져|없어집|사라지|사라져|사라집|제거)[가-힣]*)"
)
_QUANTITY_LABEL = (
    r"확률|경우의\s*수|경우|가지\s*수|가짓수|개수|넓이|면적|길이|부피|각도|높이|거리|둘레"
    r"|평균|기울기|상대도수|도수|중앙값|최빈값|[xy]\s*좌표"
)
_QUANTITY_LINE_WRAPPING = re.compile(rf"((?:{_QUANTITY_LABEL})[ \t]*(?:[:：=]|[은는이가]))[ \t]*\r?\n[ \t]*")
_QUANTITY_GOAL = re.compile(
    rf"(?P<label>{_QUANTITY_LABEL}|몇\s*가지)(?:을|를|인지)?\s*"
    r"(?:(?:각각|모두)\s*)?(?:구[하해]|얼마|어떻게\s*되는지)"
)
_QUANTITY_VALUE = (
    rf"(?:{_EXACT_OUTPUT_VALUE}|[영공일이삼사오육칠팔구십백천만]+(?:\s*분의\s*[영공일이삼사오육칠팔구십백천만]+)?)"
    r"\s*(?:\\?%|％|퍼센트|[cmk]?m(?:\^[23]|[²³23])?|(?:세?제곱\s*)?(?:센티|밀리|킬로)?미터|도|°|개|가지|명|장|번)?"
)
_ASSERTED_VALUE_COPULA = r"입니다|이에요|예요|이다|이죠|죠|이고|이며|이므로|[이가]?\s*(?:나와요|돼요|되겠죠)"
_ASSERTED_VALUE_END = rf"(?={_ASSERTED_VALUE_COPULA}|[.!;。\n]|$)"
_QUANTITY_CLAIM = re.compile(
    rf"(?P<label>{_QUANTITY_LABEL})\s*(?:은|는|이|가|[:：=]|(?:을|를)\s*(?:구|계산)하면)\s*"
    rf"(?:(?:모두|총|정확히|약)\s*)?{_QUANTITY_VALUE}\s*{_ASSERTED_VALUE_END}"
)
_REVERSED_QUANTITY_CLAIM = re.compile(
    rf"(?<![\w.]){_QUANTITY_VALUE}(?:이|가)\s*(?:[가-힣 \t]{{0,40}}?\s*)?"
    rf"(?P<label>{_QUANTITY_LABEL}){_ASSERTED_VALUE_END}"
)
_TERMINAL_ANSWER = re.compile(
    rf"(?:정답|최종\s*답|답)(?:은|이|[:：=])\s*(?:{_QUANTITY_VALUE}|[①-⑳])"
    rf"\s*{_ASSERTED_VALUE_END}"
)
_NATIVE_COUNT = r"(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스무)\s*(?:개|가지|명|장|번)"
_UNLABELED_ANSWER = re.compile(
    r"\s*(?:(?:따라서|그러므로|그래서|결국|즉|계산하면|그\s*결과(?:는)?)[:,：]?\s*)?"
    r"(?:(?:모두|총|정확히|약)\s*)?(?:=\s*)?"
    rf"(?:{_QUANTITY_VALUE}|{_NATIVE_COUNT}|[①-⑳](?:번)?|[¼½¾⅐-⅞])\s*"
    rf"(?:{_ASSERTED_VALUE_COPULA})?[.!。！]*\s*"
)
_QUANTITY_PART = re.compile(
    r"(?P<remaining>남은|남을|남는|나머지|남겨진)|(?P<removed>작은|잘라\s*낸|제거한)|(?P<whole>전체|원래|처음의|큰)"
)
_COUNT_SUBSET = re.compile(r'(?:만족하는|만족할|되는|될|만드는|만들|고르는|고를|뽑는|뽑을|나오는|나온|나올|이기는|이길|나타나는|나타날)\s*$')


def substitution_claims(text):
    """검산에서 양변을 한 값, 두 값 또는 등호 연결식으로 적은 경우를 읽는다."""
    marker = re.search(r'검산|대입|넣으면|넣어\s*보면', text)
    if marker is None:
        return text, []
    values = []

    def extract(match):
        side = match['side']
        first = tuple(part.strip().rstrip('.') for part in match['first'].split('='))
        if second := match['second']:
            # 쉼표와 조사로 두 값을 나열하면 좌변, 우변 차례로 읽는다.
            values.extend(((0, first), (1, (second.strip().rstrip('.'),))))
        else:
            values.extend((index, first) for index in (
                (0,) if side in {'좌변', '왼쪽'} else (1,) if side in {'우변', '오른쪽'} else (0, 1)
            ))
        # '좌변=식=값'의 첫 등호를 선형 등식으로 다시 읽지 않는다.
        return ' '

    prefix, check = text[:marker.start()], text[marker.start():]
    check = re.sub(r'\\(?:text|mathrm)\{(좌변|우변|양변|양쪽)\}', r'\1', check)
    return prefix + _SUBSTITUTION_CLAIM.sub(extract, check), values


def substitution_mismatch(claims, observed):
    try:
        sides = guided_feedback._sides(observed['source']['equation'], observed['source']['variable'])
        expected = tuple(coefficient * observed['solution'] + constant for coefficient, constant in sides)
        return any(step_verifier.expression_value(item, '')[1] != expected[side]
                   for side, values in claims for item in values)
    except ValueError:
        return True


def scaling_checks(text, observed):
    """등식의 소수·분모가 모두 없어진다는 주장만 정확한 전개 결과와 대조한다."""
    if not _SCALE_EFFECT.search(text):
        return False, False
    source, solution = observed['source'], observed['solution']
    previous, _ = guided_feedback.verified_hint_steps(observed['verification'])
    variable = source['variable']
    current = previous['text'] if previous else source['equation']
    checked = False
    for sentence in _OUTPUT_SENTENCE.split(text):
        # 눈으로 확인해 보라는 질문, 부분 제거, 부정 표현은 전부 없어진다는 주장과 다르다.
        effects = [effect for effect in _SCALE_EFFECT.finditer(sentence)
                   if not re.search(r'는지|(?:지|진|지는)\s*(?:않|못)', sentence[effect.start():effect.end() + 6])]
        steps = [step for step in _SCALE_STEP.finditer(sentence) if step['operation'] or step['marked']]
        if effects and len(steps) == 1:
            step = steps[0]
            try:
                sides = guided_feedback._sides(current, variable)
                factor = step_verifier.expression_value(step['number'], '')[1]
            except ValueError:
                return True, True
            if not factor:
                return True, True
            if step['marked'] == '/' or step['operation'] in {'나누', '나눠'}:
                factor = 1 / factor
            # 소수와 분수가 섞인 원문에서 분모만 없앤 결과에는 여전히 소수 항이 있을 수 있다.
            decimal = re.search(r'(?<![\d.])\d*\.\d+', current)
            mixed = bool(decimal and '/' in current)
            if not mixed:
                checked = True
                if any((value * factor).denominator != 1 for side in sides for value in side):
                    return True, True
        # 해설에 먼저 쓴 유효한 중간식이 있으면 그 다음 연산의 기준으로 삼는다.
        equations, _, _ = read_output_math(sentence)
        for equation in equations:
            try:
                parsed = step_verifier._equation(equation, variable)
                if parsed['coefficient'] and parsed['root'] == solution and not parsed['complete']:
                    current = equation
            except ValueError:
                continue
    return checked, False


def _quantity_key(label):
    label = re.sub(r'\s+', '', label)
    if label in {'경우의수', '경우', '가지수', '가짓수', '개수', '몇가지'}:
        return '개수'
    return '넓이' if label == '면적' else label


def _quantity_part(sentence, end, key):
    prefix = re.split(r'[,;]', sentence[max(0, end - 40):end])[-1]
    if key in {'x좌표', 'y좌표'}:
        point = re.search(r"(?<![A-Za-z])(?:점\s*)?([A-Z]['′]?)\s*(?:점\s*)?의\s*$", prefix)
        return point[1].replace('′', "'") if point else None
    parts = list(_QUANTITY_PART.finditer(prefix))
    if parts:
        return parts[-1].lastgroup
    return 'subset' if key == '개수' and _COUNT_SUBSET.search(prefix) else None


def _target_value_exposed(text, target):
    """확인한 문제에서 요구한 양을 단정하는 수치 결론과 중간 양을 구분한다."""
    goals = {}
    for sentence in _OUTPUT_SENTENCE.split(output_notation(target)):
        for goal in _QUANTITY_GOAL.finditer(sentence):
            key = _quantity_key(goal['label'])
            goals.setdefault(key, set()).add(_quantity_part(sentence, goal.start(), key))
    if not goals:
        return False
    for sentence in _OUTPUT_SENTENCE.split(text):
        for pattern in (_QUANTITY_CLAIM, _REVERSED_QUANTITY_CLAIM):
            for claim in pattern.finditer(sentence):
                key = _quantity_key(claim['label'])
                parts = goals.get(key)
                if parts:
                    part = _quantity_part(sentence, claim.start('label'), key)
                    if part is None or None in parts or part in parts:
                        return True
    return False


def _without_given_conditions(value, target):
    """확인된 문제에서 가져온 조건을 질문이나 정보 확인에 쓴 경우만 제외한다."""
    stem = output_notation(re.split(r"[①-⑳]", target, maxsplit=1)[0])

    def key(match):
        try:
            return match['name'], step_verifier.expression_value(match['number'], '')[1]
        except ValueError:
            return None

    given = {assignment for match in _GIVEN_CONDITION.finditer(stem) if (assignment := key(match)) is not None}
    # 새 수치나 정답을 제시하는 응답은 기존 공개 검사에 그대로 맡긴다.
    if not given or _NUMERIC_CONCLUSION.search(value):
        return value

    sentences = _OUTPUT_SENTENCE.split(value)
    for index, sentence in enumerate(sentences):
        if re.search(r"[?？]\s*$|(?:구할|알\s*수|확인할)\s*(?:수\s*)?없|추가\s*정보가\s*필요", sentence):
            sentences[index] = _GIVEN_CONDITION.sub(lambda match: ' ' if key(match) in given else match[0], sentence)
    filtered = ''.join(sentences)
    return value if set(_OUTPUT_NUMBER.findall(filtered)) - set(_OUTPUT_NUMBER.findall(stem)) else filtered


def _output_equations(value):
    for match in re.finditer(r"[A-Za-z0-9_(){}+*/=.^\\-][A-Za-z0-9_(){}+*/=.^\\ \t-]*", value):
        fragment = re.sub(r"^\.\s+", "", match.group().strip()).rstrip(".")
        parts = fragment.split("=")
        for left, right in zip(parts, parts[1:]):
            yield match.start(), match.end(), left.strip() + "=" + right.strip()


def read_output_math(value, *, given_target=None):
    """정규화한 사본에서 검사할 수식과 수치 주장을 읽는다."""
    if given_target and _GIVEN_CONDITION.search(value):
        value = _without_given_conditions(value, given_target)
    equations = [equation for _, _, equation in _output_equations(value)]
    claims = [(label, item.strip().rstrip(".")) for label, item in re.findall(
        r"((?:정답|답|해|미지수(?:의\s*값)?|계산값|결과값|결괏값|[A-Za-z]의\s*값)\s*(?:은|는|이|가)?"
        r"|[A-Za-z](?:은|는|이|가))\s*[:：=]?\s*([+\-]?\s*(?:\d|\()[0-9()+*/. \t-]*)", value)]
    expansions = re.findall(r"([A-Za-z0-9()+*/.\-]+)\s*(?:을|를)?\s*전개하면\s*([A-Za-z0-9()+*/.\-]+)", value)
    return equations, claims, expansions


def conflicting_conclusions(text):
    """같은 양의 결론끼리, 또는 결론에 적힌 단순 계산과 그 결과를 대조한다."""
    claims = {}
    for match in re.finditer(
        r'(?P<label>(?:구하는|남은|전체|색칠한)\s*(?:넓이|길이|부피)|정답|최종\s*답|최종\s*결과)\s*(?:은|는|[:：=])[ \t]*'
        r'(?P<calculation>(?:\n?[ \t]*(?:[가-힣 \t+*/-]{1,48}=[ \t]*)?[^가-힣\n!?。]{1,96}?=)?)[ \t]*'
        r'(?P<value>[+-]?\d+(?:\.\d+)?(?:/\d+)?)\s*(?P<unit>[a-zA-Z]+(?:\^?[23]|[²³])?|도|개|°)?\s*'
        r'(?:입니다|이에요|예요|이다|(?=[.!?。\n]|$))(?=[\s.!?。]|$)',
        step_verifier.normalize_math_text(text),
    ):
        label = re.sub(r'\s+', '', match['label'])
        if label in {'정답', '최종답', '최종결과'}:
            label = '정답'
        unit = (match['unit'] or '').lower().replace('²', '2').replace('³', '3').replace('^', '').replace('°', '도')
        try:
            value = step_verifier.expression_value(match['value'], '')[1]
        except ValueError:
            continue
        if calculation := match['calculation'].strip():
            expression = calculation[:-1].rsplit('=', 1)[-1].strip()
            if match['unit'] and re.fullmatch(r'[a-zA-Z]+(?:\^?[23]|[²³])?', match['unit']):
                expression = expression.replace(match['unit'], '')
            if re.fullmatch(r'[\d.()+*/\s-]+', expression):
                try:
                    if step_verifier.expression_value(expression, '')[1] != value:
                        return True
                except ValueError:
                    pass
        key = label, unit
        if key in claims and claims[key] != value:
            return True
        claims[key] = value
    return False


def terminal_answer_claim(text, target=None, *, include_unlabeled=False):
    text = _QUANTITY_LINE_WRAPPING.sub(r"\1 ", text)
    if _TERMINAL_ANSWER.search(text) or target and _target_value_exposed(text, target):
        return True
    if not include_unlabeled:
        return False
    text = re.sub(r"(?m)^[ \t]*\d{1,3}\.[ \t]+(?=\S)", "", text)
    return any(_UNLABELED_ANSWER.fullmatch(sentence) for sentence in _OUTPUT_SENTENCE.split(text))


_SINO_DIGITS = '영일이삼사오육칠팔구'
_NATIVE_DIGITS = ('', '하나', '둘', '셋', '넷', '다섯', '여섯', '일곱', '여덟', '아홉')
_NATIVE_TENS = ('', '열', '스물', '서른', '마흔', '쉰', '예순', '일흔', '여든', '아흔')


def _spoken_integer(value):
    spellings = [str(value)]
    if value == 0:
        return [*spellings, '영', '공']
    if value < 10000:
        sino = []
        for digit, unit in zip(map(int, str(value).zfill(4)), ('천', '백', '십', '')):
            if digit:
                sino.append(unit if digit == 1 and unit else _SINO_DIGITS[digit] + unit)
        spellings.append(''.join(sino))
    if value < 100:
        tens, ones = divmod(value, 10)
        spellings.append(_NATIVE_TENS[tens] + _NATIVE_DIGITS[ones])
    return spellings


def _spoken_integer_pattern(value):
    return '|'.join(word if word.isdecimal() else r'\s*'.join(word) for word in _spoken_integer(value))


def linear_answer_in_prose(text, solution, variable):
    """Recognize the known solution when it is asserted or supplied for substitution."""
    numerator, denominator = abs(solution.numerator), solution.denominator
    numerator_words = _spoken_integer_pattern(numerator)
    values = rf'(?:{numerator_words})'
    if denominator != 1:
        denominator_words = _spoken_integer_pattern(denominator)
        fraction_words = (rf'분자(?:가|는)\s*{values}\s*(?:이고|이며|,|과|와)?\s*'
                          rf'분모(?:가|는)\s*(?:{denominator_words})\s*인\s*(?:값|수)')
        divided_value = rf'{values}\s*(?:을|를)\s*(?:{denominator_words})\s*(?:으)?로\s*나눈\s*(?:값|수)'
        values = (rf'(?:{denominator_words})\s*분의\s*{values}|'
                  rf'{numerator}\s*/\s*{denominator}|{fraction_words}|{divided_value}')
    sign = r'(?:-|마이너스|음의)' if solution < 0 else r'\+?'
    value = rf'{sign}\s*(?:{values})(?![\d./])'
    insertion_context = r'(?:(?:먼저|그대로|한\s*번|(?:원래|처음)\s*(?:식|등식)에|양변에)\s*){0,3}'
    substituting = re.search(rf'(?<![\w./-]){value}\s*(?:을|를|부터|로)?\s*'
                             rf'{insertion_context}(?:대입|넣어|넣으면)', text)
    spoken_variable = {'x': '엑스', 'y': '와이', 'z': '제트'}.get(variable, '')
    variable_names = '|'.join(filter(None, (re.escape(variable), spoken_variable, '미지수', '문자')))
    # This value follows a Korean particle, so its leading boundary is supplied by the label.
    claiming = re.search(rf'(?:{variable_names})(?:의\s*값)?\s*(?:은|는|이|가)'
                         rf'\s*{value}\s*(?:입니다|이에요|예요|이죠|이다|이므로|이고|이야|[.!?]|$)', text)
    setting = re.search(rf'(?:{variable_names})(?:의\s*값)?\s*[을를]\s*{value}\s*(?:으)?로\s*(?:놓|두|둬|정하|잡)', text)
    return bool(substituting or claiming or setting)


def is_zero_form_of_solution(sides):
    """A unit-coefficient term plus a constant set to zero gives away the isolated solution."""
    return any(side.coefficient in (-1, 1) and not other.contains_variable and not other.constant
               for side, other in (sides, sides[::-1]))


_BOTH_SIDES = r'(?:양변|양쪽|등식의\s*두\s*변)\s*(?:에서|에)\s*'
_ADDEND = r'(?P<term>[A-Za-z0-9.(+*/-][A-Za-z0-9.()=+*/ \t-]{0,119}?)\s*[을를]\s*'
_ADDITIVE_VERB = r'(?P<verb>더(?:하|해|합|했)|빼|뺍|뺐)'
_ADDITIVE_OPERATIONS = (re.compile(_BOTH_SIDES + _ADDEND + _ADDITIVE_VERB),
                        re.compile(_ADDEND + _BOTH_SIDES + _ADDITIVE_VERB))
_ADDITIVE_CONTINUATION = re.compile(r'고\s*[,，]?\s*(?:그리고\s+)?')
_ADDITIVE_NEXT = re.compile(rf'(?:{_BOTH_SIDES})?{_ADDEND}{_ADDITIVE_VERB}')
_ADDITIVE_END = re.compile(r'\s*(?:면|여|서|요|어요|니다|습니다|주면|줍니다|준다|한다)?[\s.,:：]*')


def _asserted_additive_shift(prose, variable):
    # 앞뒤 등식 사이의 명시적인 덧셈·뺄셈만 읽는다. 다른 연산을 생략한 설명은 건드리지 않는다.
    if len(prose) > 300:
        return None
    step = min((found for pattern in _ADDITIVE_OPERATIONS if (found := pattern.search(prose))),
               key=lambda found: found.start(), default=None)
    if not step or re.search(r'곱하|곱해|나누|나눠|이항', prose[:step.start()]):
        return None
    coefficient, constant = 0, 0
    while step:
        try:
            terms = [step_verifier.expression_value(term, variable) for term in step['term'].split('=')]
        except ValueError:
            return None
        first = terms[0]
        if any(value != first for value in terms[1:]):
            return None
        sign = 1 if step['verb'].startswith('더') else -1
        coefficient += sign * first[0]
        constant += sign * first[1]
        if _ADDITIVE_END.fullmatch(prose, step.end()):
            return coefficient, constant
        continuation = _ADDITIVE_CONTINUATION.match(prose, step.end())
        step = _ADDITIVE_NEXT.match(prose, continuation.end()) if continuation else None
    return None


def _stated_scale_mismatch(prose, current, following):
    """같은 해라도 바로 앞에서 말한 곱셈·나눗셈과 맞지 않는 식을 걸러낸다."""
    matches = [m for m in _SCALE_STEP.finditer(prose) if m['operation'] or m['marked']]
    if len(matches) != 1:
        return False
    step, = matches
    if not re.fullmatch(r'(?:하면|면|(?:어|서|해서|하여)\s*(?:항을\s*)?정리하면)\s*[,，]?\s*', prose[step.end():]):
        return False
    try:
        factor = step_verifier.expression_value(step['number'], '')[1]
    except ValueError:
        return True
    if not factor:
        return True
    if step['marked'] == '/' or step['operation'] in {'나누', '나눠'}:
        factor = 1 / factor
    # 양변을 바꾸거나 같은 항을 이항한 형태도 허용한다.
    old = current[0][0] - current[1][0]
    new = following[0][0] - following[1][0]
    return abs(old * factor) != abs(new)


def equation_transition_mismatch(text, observed):
    """Check a stated operation against the next displayed equality."""
    if not re.search(_BOTH_SIDES, text) and not _SCALE_STEP.search(text) and not re.search(r'대입|계산하면', text):
        return False
    source, root = observed['source'], observed['solution']
    variable = source['variable']
    current = guided_feedback._sides(source['equation'], variable)
    preceding_end = 0
    for start, end, equation in _output_equations(text):
        try:
            sides = step_verifier._equation_sides(equation, variable)
        except ValueError:
            continue
        parsed = step_verifier._equation_result(*sides)
        if parsed['root'] == root:
            next_sides = tuple((side.coefficient, side.constant) for side in sides)
            prose = text[preceding_end:start]
            # 한 변수의 해를 대입한 결과는 수치여야 한다. 해가 같은 중간식도 이 주장을 증명하지 못한다.
            if re.search(r'대입(?:하면|해서|해\s*보면|하여)\s*[,，:]?\s*$', prose):
                return True
            # 한쪽 식만 계산했다고 설명한 경우 그 식의 계수와 상수가 유지되어야 한다.
            part = re.search(r'([\dA-Za-z()+*/. \t-]+)[을를]\s*계산하면\s*[,，:]?\s*$', prose)
            if part and variable in part[1]:
                try:
                    expression = step_verifier.expression_value(part[1].strip(), variable)
                except ValueError:
                    return True
                if expression not in next_sides:
                    return True
            if _stated_scale_mismatch(prose, current, next_sides):
                return True
            if (shift := _asserted_additive_shift(prose, variable)) is not None:
                for ordered in (next_sides, next_sides[::-1]):
                    changes = tuple((after[0] - before[0], after[1] - before[1])
                                    for before, after in zip(current, ordered))
                    if changes[0] == changes[1] and changes[0] != shift:
                        return True
            if not parsed['complete']:
                current = next_sides
            preceding_end = end
        elif not any(side.contains_variable for side in sides):
            # 같은 항을 양변에 더하거나 빼도 유일해를 가진 등식이 수치 항등식으로 바뀌지 않는다.
            if _asserted_additive_shift(text[preceding_end:start], variable) is not None:
                return True
    return False
