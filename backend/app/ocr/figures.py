"""잘라낸 도형의 관찰·미지수·불확실성을 본문과 별도로 보존한다."""

from contextlib import closing
from dataclasses import replace
import json
import re
from time import monotonic

from .images import Region, prepare, region_box
from .llama import Backend


FIGURE_PROMPT = (
    '그림에서 직접 보이는 점 이름, 선 연결, 각도 표시, x의 위치를 한국어로 읽으세요. '
    '계산과 추측은 하지 마세요. JSON만 출력하세요: '
    '{"observations": ["읽은 정보"], "targets": ["미지수의 위치"], "unreadable": ["읽지 못한 부분"]} '
    '각 목록은 세 개 이하로 짧게 쓰세요.'
)


def parse_figure(text):
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    value = json.loads(cleaned)
    keys = {"observations", "targets", "unreadable"}
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError("도형 응답의 필수 필드가 없습니다.")
    if any(not isinstance(value[key], list) or len(value[key]) > 10 or any(
        not isinstance(item, str) or not item.strip() or len(item) > 300
        for item in value[key]
    ) for key in keys):
        raise ValueError("도형 응답의 항목 형식이 올바르지 않습니다.")
    if not any(value.values()):
        raise ValueError("도형에서 읽은 정보가 없습니다.")
    return value


def angle_values(text):
    # 선택지는 주어진 조건과 비교하지 않는다. 서로 다른 각을 수치만으로 묶지 않는다.
    text = re.split(r"①|\\textcircled\s*\{1\}", text, maxsplit=1)[0]
    text = text.replace(r"\angle", "∠").replace(r"\circ", "°")
    text = re.sub(r"[{}^\s]", "", text)
    result = []
    for match in re.finditer(r"(?:∠|각)([A-Za-z]{1,3})(?:의크기)?(?:=|:|는|은)(\d+(?:\.\d+)?)(?:°|도)", text):
        name, value = match.groups()
        result.append((name, float(value), match.group()))
    for match in re.finditer(r"(?:점)?([A-Za-z]{1,3})(?:에서의|에서표시된|의)(?:각도|각)(?:는|은|=|:)(\d+(?:\.\d+)?)(?:°|도)", text):
        name, value = match.groups()
        result.append((name, float(value), match.group()))
    return result


def angle_conflicts(baseline, observation):
    conflicts = []
    for first_name, first_value, first_text in angle_values(baseline):
        for second_name, second_value, second_text in angle_values(observation):
            exact = first_name == second_name or (
                len(first_name) == len(second_name) == 3 and first_name == second_name[::-1]
            )
            # 한 글자 각 이름은 여러 각을 뜻할 수 있으므로 '가능성'으로만 알린다.
            possible = (len(first_name) == 3 and len(second_name) == 1 and first_name[1] == second_name) or (
                len(second_name) == 3 and len(first_name) == 1 and second_name[1] == first_name
            )
            if (exact or possible) and first_value != second_value:
                conflicts.append({
                    "code": "figure_angle_conflict",
                    "message": ("본문과 그림에서 같은 각으로 보이는 표기의 수치가 다릅니다. "
                                "원본에서 각의 위치와 숫자를 확인해 주세요."),
                    "first_text": first_text, "second_text": second_text,
                    "first_label": "본문 판독", "second_label": "그림 판독",
                    "match": "exact_label" if exact else "possible_vertex",
                })
    return conflicts


def extract_figures(image, detection, backend, baseline):
    """원본 좌표로 도형만 잘라 읽는다. 실패한 원문도 진단용으로 보존한다."""
    report = {"schema_version": "figure-reading-v1", "status": "not_run", "regions": []}
    conditions, warnings = [], []
    if not detection or detection.get("status") != "detected" or not detection.get("layout"):
        return report, conditions, warnings
    layout = detection["layout"]
    if layout.get("image_size") != list(image.size):
        raise ValueError("도형 좌표와 방향 보정 이미지 크기가 다릅니다.")
    nodes = [node for node in layout["regions"] if node["kind"] == "figure"]
    nodes.sort(key=lambda node: node.get("reading_order", 0))
    if not nodes:
        return report, conditions, warnings
    deadline = monotonic() + 120
    if len(nodes) > 4:
        warnings.append({"code": "figure_limit", "message": "도형이 많아 네 영역까지만 판독했어요. 나머지 그림은 원본에서 확인해 주세요."})
    for number, node in enumerate(nodes[:4], start=1):
        record = {"region_id": node["id"], "bbox": node["bbox"], "status": "failed", "raw_text": ""}
        report["regions"].append(record)
        started = monotonic()
        try:
            remaining = deadline - started
            if remaining <= 1:
                raise TimeoutError("도형 판독 시간 예산을 초과했습니다.")
            region = Region("figure-" + node["id"], "figure", tuple(node["bbox"]))
            region_box(image, region)
            content, _ = prepare(image, region)
            current = replace(backend, timeout=min(backend.timeout, remaining, 60)) if isinstance(backend, Backend) else backend
            complete = None
            with current.connect() as client:
                with closing(client.stream(content, FIGURE_PROMPT, max_tokens=512)) as events:
                    for event in events:
                        if event["type"] == "delta":
                            record["raw_text"] += event["text"]
                        elif event["type"] == "complete":
                            complete = event
                            record["raw_text"] = event["text"]
                        if monotonic() >= deadline:
                            raise TimeoutError("도형 판독 시간 예산을 초과했습니다.")
            if complete is None or complete["finish_reason"] != "stop":
                raise ValueError("도형 판독이 끝까지 완료되지 않았습니다.")
            value = parse_figure(record["raw_text"])
            record.update(status="completed", **value)
            warnings.append({"code": "figure_unverified", "message": f"그림 {number}의 설명은 모델 판독 후보입니다. 점·선의 연결과 각도 표시를 원본과 확인해 주세요."})
            for observation in value["observations"]:
                conflicts = angle_conflicts(baseline, observation)
                warnings.extend({**warning, "region_id": node["id"]} for warning in conflicts)
                conditions.append({
                    "kind": "note", "label": f"그림 {number} · " + ("확인 필요" if conflicts else "관찰"),
                    "value": ("미확정(본문과 각도 표기 대조 필요): " if conflicts else "") + observation,
                    "value_format": "text", "source_text": observation,
                })
            for target in value["targets"]:
                conditions.append({"kind": "note", "label": f"그림 {number} · 미지수 위치",
                                   "value": "구할 대상(값 미확정): " + target,
                                   "value_format": "text", "source_text": target})
            for unreadable in value["unreadable"]:
                conditions.append({"kind": "note", "label": f"그림 {number} · 판독 불가",
                                   "value": "미확정: " + unreadable, "value_format": "text", "source_text": unreadable})
            if value["unreadable"]:
                warnings.append({"code": "figure_unreadable", "message": f"그림 {number}에 확정하지 못한 정보가 있어요. 원본과 비교해 주세요."})
        except Exception as error:
            record["error"] = str(error)
            warnings.append({"code": "figure_read_failed", "message": f"그림 {number}의 연결 관계·각도 판독을 완료하지 못했어요. 그림 정보가 없는 것으로 간주하지 마세요."})
        finally:
            record["seconds"] = round(monotonic() - started, 3)
    successes = sum(record["status"] == "completed" for record in report["regions"])
    report["status"] = "completed" if successes == len(nodes) else "partial" if successes else "failed"
    return report, conditions, warnings
