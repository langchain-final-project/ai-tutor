"""Classify stated proportional relations; never solve or fill missing table cells."""

from dataclasses import dataclass
from fractions import Fraction
from html.parser import HTMLParser
import re

from .unit_type_matcher import canonical, stem


PROPORTION_UNIT = (1, 1, "04")
DIRECT_APPLICATION = "7104024"
INVERSE_APPLICATION = "7104038"
APPLICATION_TYPES = {DIRECT_APPLICATION, INVERSE_APPLICATION}


@dataclass(frozen=True)
class ProportionFocus:
    type_code: str | None
    reason: str


class _TableRows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in {"td", "th"} and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.cell is not None:
            self.row.append("".join(self.cell))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def _number(value):
    value = canonical(value).replace(",", "")
    fraction = re.fullmatch(r"\\frac\{([+-]?\d+)\}\{([+-]?\d+)\}", value)
    if fraction:
        value = fraction[1] + "/" + fraction[2]
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?(?:/[+-]?\d+)?", value):
        raise ValueError("A visible numeric cell is required")
    return Fraction(value)


def _table_kind(text):
    if re.search(r"미확정|모델\s*간|판독\s*(?:불가|차이)", text):
        return None
    parser = _TableRows()
    parser.feed(text)
    rows = parser.rows + [line.strip().strip("|").split("|") for line in text.splitlines() if "|" in line]
    axis = lambda cell: re.fullmatch(r"([xy])(?:\([^)]*\))?", canonical(cell))
    values = {}
    for row in rows:
        if row and (match := axis(row[0])):
            cells = [cell for cell in row[1:] if canonical(cell) not in {"...", "…", "⋯"}]
            # Two cells alone may just be the x/y header of a vertical table.
            if cells and not axis(cells[0]):
                if match[1] in values:
                    return None  # Do not combine different tables into one relation.
                values[match[1]] = cells
    if set(values) != {"x", "y"} or len(values["x"]) != len(values["y"]) or len(values["x"]) < 3:
        return None
    try:
        pairs = [(_number(x), _number(y)) for x, y in zip(values["x"], values["y"])]
        if len({x for x, _ in pairs}) < 3 or any(x == 0 for x, _ in pairs):
            return None
        ratios = {y / x for x, y in pairs}
        products = {x * y for x, y in pairs}
        if len(ratios) == 1 and next(iter(ratios)) != 0:
            return "direct"
        if len(products) == 1 and next(iter(products)) != 0:
            return "inverse"
        return "other"
    except (ValueError, ZeroDivisionError):
        return None


def read_proportion_focus(text):
    body = canonical(stem(text)).lower()
    # A relationship in an explicitly named later unit belongs to that unit.
    if re.search(r"일차함수|이차함수|일차방정식|이차방정식|연립|부등식|기울기|절편", body):
        return None
    if not ("x" in body and "y" in body and re.search(r"관계|비례", body)):
        return None
    if not re.search(r"(?:\d|[xy])원|금액|가격|요금|수량|개수|거리|시간|넓이|부피|물통|기름|열량|톱니|기계|기압|타일|실생활", body):
        return None
    # Fixed charges and discounts need a different model than constant unit price.
    if re.search(r"기본요금|가입비|배송비|할인|추가요금|거스름돈|비례(?:하지|하지는|가아닌)", body):
        return None
    if re.search(r"y=[^가-힣,;。?]*x[+-]\d", body):
        return None
    kinds = set()
    if "정비례" in body:
        kinds.add("direct")
    if "반비례" in body:
        kinds.add("inverse")
    number = r"[+-]?\d+(?:\.\d+)?"
    boundary = r"(?![a-z0-9+*/^.\-])"
    for match in re.finditer(rf"y=({number})\*?x{boundary}", body):
        if _number(match[1]) != 0:
            kinds.add("direct")
    for pattern in (rf"y=({number})/x{boundary}", rf"y=\\frac\{{({number})\}}\{{x\}}", rf"x\*?y=({number}){boundary}"):
        for match in re.finditer(pattern, body):
            if _number(match[1]) != 0:
                kinds.add("inverse")
    # Constant unit price, variable quantity, variable total: same structure for any item/price.
    price = re.search(rf"(?:(?P<tag>{number})원짜리|(?:한개에|개당|1개에)(?P<unit>{number})원)", body)
    quantity = re.search(r"(?:개수|갯수|수량)(?:를|을|는|은|가|이)?([xy])", body)
    total = re.search(r"(?:금액|가격|요금|대금)(?:를|을|는|은|가|이)?([xy])", body)
    if price and quantity and total and quantity[1] != total[1] and _number(price['tag'] or price['unit']) != 0:
        kinds.add("direct")
    # Variable unit price and quantity, explicitly fixed total price.
    unit_price = re.search(r"(?:한개에|개당)([xy])원", body)
    count = re.search(r"([xy])개", body)
    fixed_total = re.search(rf"(?:가격|금액|총액|대금)(?:이|가|은|는)?({number})원", body)
    if (unit_price and count and unit_price[1] != count[1]
            and fixed_total and _number(fixed_total[1]) != 0):
        kinds.add("inverse")
    table = _table_kind(text)
    if table:
        kinds.add(table)
    if not kinds:
        return ProportionFocus(None, "정비례·반비례를 구분할 수 있는 관계식이나 수량 조건이 부족해 자동 선택을 보류했어요.")
    if kinds == {"direct"}:
        return ProportionFocus(DIRECT_APPLICATION, "수량과 금액 등의 일정한 비율을 확인해 정비례의 실생활 활용으로 분류했어요.")
    if kinds == {"inverse"}:
        return ProportionFocus(INVERSE_APPLICATION, "두 수량의 곱이 일정한 관계를 확인해 반비례의 실생활 활용으로 분류했어요.")
    return ProportionFocus(None, "본문과 표의 관계가 일치하지 않거나 정비례·반비례 근거가 충돌해 자동 선택을 보류했어요.")
