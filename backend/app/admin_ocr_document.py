# 원본 OCR 응답과 편집용 블록 분리

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, model_validator


BlockKind = Literal['text', 'formula', 'table', 'figure', 'graph', 'unreadable', 'other']


class OcrDocumentBlock(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: StrictStr
    kind: BlockKind
    label: StrictStr
    text: StrictStr = ''
    rows: list[list[StrictStr]] = Field(default_factory=list)
    conditions: list[StrictStr] = Field(default_factory=list)
    formulas: list[StrictStr] = Field(default_factory=list)
    body_match: StrictStr | None = None

    @model_validator(mode='after')
    def shape(self):
        if not self.id.strip():
            raise ValueError('편집 항목 ID가 필요합니다.')
        if self.rows and (not self.rows[0] or any(len(row) != len(self.rows[0]) for row in self.rows)):
            raise ValueError('표의 행마다 같은 수의 칸이 필요합니다.')
        if self.rows and self.kind != 'table':
            raise ValueError('행·열 데이터는 표 항목에만 저장할 수 있습니다.')
        return self


class OcrCorrectionDocument(BaseModel):
    model_config = ConfigDict(extra='forbid')
    schema_version: Literal['ocr-document-v1'] = 'ocr-document-v1'
    body: StrictStr
    blocks: list[OcrDocumentBlock] = Field(default_factory=list)

    @model_validator(mode='after')
    def unique_blocks(self):
        if len({block.id for block in self.blocks}) != len(self.blocks):
            raise ValueError('편집 항목 ID가 중복됩니다.')
        return self


def editing_document(record):
    # 중첩 구조와 편집기 미지원 항목도 raw_response_json에 원문 그대로 보존
    body = record.get('ocr_text') or ''
    document = {'schema_version': 'ocr-document-v1', 'body': body, 'blocks': []}
    raw_text = record.get('raw_response_json')
    try:
        raw = json.loads(raw_text) if raw_text is not None else {}
    except (ValueError, TypeError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}

    def add(kind, label, text, *, rows=None, body_match=None):
        if text is None and not rows:
            return
        if not isinstance(text, str):
            text = json.dumps(text, ensure_ascii=False) if text is not None else ''
        document['blocks'].append({
            'id': 'ocr-block-' + str(len(document['blocks']) + 1), 'kind': kind,
            'label': label, 'text': text, 'rows': rows or [], 'conditions': [], 'formulas': [],
            'body_match': body_match,
        })

    if record.get('equation_latex'):
        add('formula', '수식 전사', record['equation_latex'])
    if record.get('figure_text'):
        add('figure', '도형 전사', record['figure_text'])
    for match in re.finditer(r'\\\((.*?)\\\)|\\\[(.*?)\\\]|\$\$(.*?)\$\$|(?<!\$)\$([^$\n]+)\$', body, re.S):
        add('formula', '본문의 수식', next(value for value in match.groups() if value is not None), body_match=match.group())

    hybrid = raw.get('hybrid_transcription')
    trained = raw.get('trained_transcription')
    sections = hybrid.get('merged_sections') if isinstance(hybrid, dict) else None
    if not isinstance(sections, dict):
        sections = trained.get('sections') if isinstance(trained, dict) else None
    if isinstance(sections, dict):
        for heading, value in sections.items():
            if heading == '[본문과 선택지]':
                # 본문이 다르면 원문도 별도 제공
                if value != body:
                    add('text', str(heading), value)
                continue
            kind = 'table' if heading == '[표]' else 'figure' if heading == '[그림에 표시된 정보]' else 'unreadable' if heading == '[판독 불가]' else 'other'
            add(kind, str(heading), value)

    extraction = raw.get('condition_extraction')
    if isinstance(extraction, dict):
        conditions = extraction.get('conditions', [])
        for item in conditions if isinstance(conditions, list) else [conditions]:
            if not isinstance(item, dict):
                add('other', '구조를 확인할 조건', item)
                continue
            label, value = item.get('label', '인식 조건'), item.get('value', '')
            kind = 'formula' if item.get('kind') == 'formula' else 'graph' if '그래프' in str(label) else 'table' if str(label).startswith('표') else 'unreadable' if '판독 불가' in str(label) else 'figure'
            add(kind, str(label), value)

    regions = raw.get('regions', [])
    for item in regions if isinstance(regions, list) else [regions]:
        if not isinstance(item, dict):
            add('other', '원본 영역 데이터', item)
            continue
        kind = {'formula': 'formula', 'table': 'table', 'figure': 'figure', 'graph': 'graph'}.get(item.get('kind'))
        if kind:
            table = item.get('table')
            rows = table.get('rows') if isinstance(table, dict) else None
            cells = table.get('cells', []) if isinstance(table, dict) else []
            if isinstance(cells, list) and any(isinstance(cell, dict) and
                    (cell.get('rowspan', 1) != 1 or cell.get('colspan', 1) != 1) for cell in cells):
                # 병합 셀의 구조 손실을 막기 위해 평면 편집 제한
                rows = None
            if not isinstance(rows, list) or not rows or not rows[0] or any(not isinstance(row, list) for row in rows) or any(len(row) != len(rows[0]) for row in rows):
                rows = None
            if rows is not None:
                rows = [[value if isinstance(value, str) else json.dumps(value, ensure_ascii=False) for value in row] for row in rows]
            add(kind, '인식 영역 ' + str(item.get('id', '')), item.get('text', ''), rows=rows)
    # 파서 버전과 모델별 메타데이터를 포함한 전체 원문 유지
    return document
