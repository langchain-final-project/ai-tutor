from app.admin_ocr_sections import ReviewedSections, recognized_sections
from app.ocr.trained import HEADINGS, parse_transcription


def test_saved_label_roundtrips_through_the_model_training_format():
    values = {'body': '문제 $x^2$\n① 26°', 'table': '| x | y |\n| 1 | 2 |',
              'visual': '각 x: 꼭짓점 C, 두 변 CD·CE', 'unreadable': '좌표 숫자 판독 불가'}
    text = ReviewedSections(**values).transcription()
    parsed, _, _ = parse_transcription(text)
    assert list(parsed.values()) == list(values.values())
    assert list(parsed) == list(HEADINGS)


def test_missing_information_is_unknown_and_legacy_conditions_are_retained():
    assert recognized_sections({}, '본문') == {'body': '본문', 'table': None, 'visual': None, 'unreadable': None}
    raw = {'condition_extraction': {'conditions': [
        {'label': '표 · 원문 전사', 'source_text': '| 1 | 2 |'},
        {'label': '그림 · 판독 후보', 'value': 'B-C-E가 한 직선 위'},
        {'label': '판독 불가 · 미확정', 'value': '각도 숫자 불명확'},
    ]}}
    assert recognized_sections(raw, '본문') == {'body': '본문', 'table': '| 1 | 2 |',
        'visual': 'B-C-E가 한 직선 위', 'unreadable': '각도 숫자 불명확'}
