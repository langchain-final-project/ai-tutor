"""Normalize explicit student measurements in the unit of the confirmed problem.

The calling verifier still checks the dimension and the mathematical expression.
Never convert the givens, infer an omitted unit, or treat a conversion as proof.
"""

from fractions import Fraction
import re


# Each entry gives the exponent of ten relative to a metre. A litre is a
# cubic decimetre and a millilitre is a cubic centimetre.
_METRIC = {'mm': -3, 'cm': -2, 'dm': -1, 'm': 0, 'km': 3}
_VOLUME = {'L': 'dm', 'mL': 'cm', 'ml': 'cm'}
_LENGTH_WORDS = {
    '밀리미터': 'mm', '센티미터': 'cm', '데시미터': 'dm', '미터': 'm', '킬로미터': 'km',
}
_SPELLINGS = {
    **_LENGTH_WORDS,
    **{prefix + name: symbol + suffix
       for prefix, suffix in (('제곱', '^2'), ('세제곱', '^3'))
       for name, symbol in _LENGTH_WORDS.items()},
    '밀리리터': 'mL', '리터': 'L', '㎜': 'mm', '㎝': 'cm', '㎞': 'km',
    '㎟': 'mm^2', '㎠': 'cm^2', '㎡': 'm^2', '㎢': 'km^2',
    '㎣': 'mm^3', '㎤': 'cm^3', '㎥': 'm^3', '㎦': 'km^3',
}
_ALIAS = re.compile(r'(?<=[\dπ)])(' + '|'.join(_SPELLINGS) + r')')
_UNIT = re.compile(r'(?P<name>mm|cm|dm|km|mL|ml|m|L)(?:\^(?P<dim>[23]))?')
_QUANTITY = re.compile(r'(?<=[\dπ)])' + _UNIT.pattern + r'(?![\w^])')
_NUMBER = r'(?:\d{1,18}(?:\.\d{1,18})?|\.\d{1,18})'
_VALUE = re.compile(rf'(?P<sign>[+-]?)(?P<number>{_NUMBER})?(?P<pi>π)?(?:/(?P<divisor>\d{{1,18}}))?')


def _coefficient(value, exponent):
    """Keep π symbolic and convert terminating decimals or fractions exactly."""
    if value.startswith('(') and value.endswith(')'):
        value = value[1:-1]
    match = _VALUE.fullmatch(value)
    if not match or not (match['number'] or match['pi']):
        raise ValueError('Write the measured value separately from the formula')
    denominator = int(match['divisor'] or 1)
    if not denominator:
        raise ValueError('Zero measurement denominator')
    amount = Fraction(match['number'] or 1) * Fraction(10) ** exponent / denominator
    numerator = str(amount.numerator) + (match['pi'] or '')
    return match['sign'] + numerator + (f'/{amount.denominator}' if amount.denominator != 1 else '')


def normalize_measurements(text: str, target: str | None) -> str:
    """Convert scalar sides of a compact equality, preserving each written power.

    A compound expression in a foreign unit is ambiguous. Leave it for
    confirmation instead of scaling only its last number or dropping the unit.
    """
    if not target:
        return text
    destination = _UNIT.fullmatch(target.replace('²', '^2').replace('³', '^3'))
    if not destination:
        return text
    base = destination['name']
    text = _ALIAS.sub(lambda m: _SPELLINGS[m[1]], text).replace('²', '^2').replace('³', '^3')
    text = re.sub(r'\^\{([23])\}', r'^\1', text)
    if not _QUANTITY.search(text):
        return text
    parts = re.split(r'([=,;])', text)
    for i in range(0, len(parts), 2):
        side = parts[i]
        for match in _QUANTITY.finditer(side):
            source = match['name']
            if source in _VOLUME and match['dim']:
                raise ValueError('Unexpected power on a volume')
            power = 3 if source in _VOLUME else int(match['dim'] or 1)
            if source == base or (base in _VOLUME and power != 3):
                continue
            if match.end() != len(side):
                raise ValueError('Cannot infer units inside a compound expression')
            exponent = (_METRIC[_VOLUME.get(source, source)] - _METRIC[_VOLUME.get(base, base)]) * power
            suffix = base if base in _VOLUME or power == 1 else f'{base}^{power}'
            parts[i] = _coefficient(side[:match.start()], exponent) + suffix
    return ''.join(parts)
