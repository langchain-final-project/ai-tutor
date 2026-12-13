"""Partition visual input without changing OCR text, original pixels or answers.

Layout boxes are only hints: a formula box can be misclassified as a figure.
Terra resolves these ambiguous containers before any pixels are hidden from Qwen.
The resulting native-pixel crop/mask plan is shared by OCR and the solver package.
"""

from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import math


SCHEMA = "visual-routing-v1"
PROMPT = r"""수학 문제 사진을 본문 OCR용 이미지와 시각 자료로 분리할 좌표만 정하세요.
문제를 풀거나 본문을 전사하거나 도형을 코드로 그리지 마세요.
첫 이미지 figure-1은 전체 문제입니다. 추가 이미지는 같은 원본의 세부 영역입니다.
모든 bbox와 mask_boxes, preserve_boxes는 첫 전체 이미지 기준 [left,top,right,bottom],
왼쪽 위 0,0 오른쪽 아래 1000,1000의 정규화 정수 좌표입니다.
레이아웃 검출 힌트는 오분류/누락이 있을 수 있습니다. 실제 사진 내용으로 판단하세요.

고정 규칙:
1. 본문·수식·수식 선택지·표는 Qwen이 읽습니다. 이 부분은 가리지 마세요.
2. <보기>가 글·수식만 있는 상자이면 groups에 넣지 마세요. 테두리는 도형이 아닙니다.
3. <보기>가 도형만 있으면 kind=example, content=visual. 제목·ㄱ·ㄴ·도형을 모두 포함한
   상자 전체를 bbox와 mask_boxes의 한 영역으로 지정하세요.
4. <보기>에 글·수식·도형이 섞이면 kind=example, content=mixed. bbox는 상자 전체,
   mask_boxes는 도형 부분만, preserve_boxes는 보존할 글·수식·표 부분입니다.
5. 도형으로 된 선택지는 kind=choices로 번호와 모든 도형이 함께 들어가는 전체 선택지
   묶음을 지정하세요. 번호를 빼고 도형만 잘라서는 안 됩니다. 전부 도형이면 content=visual,
   mask_boxes=[bbox]입니다. 글·수식 선택지도 섞였으면 content=mixed이고 도형 선택지의
   번호+도형 영역만 가립니다. 글·수식 선택지는 preserve_boxes로 보호하세요.
6. '오른쪽 그림과 같은 원기둥'처럼 독립된 그림은 kind=figure 또는 graph, content=visual.
   길이·반지름·높이·단위·점선·축·눈금·점 이름까지 포함해 그림 전체를 크롭하고 가리세요.
   이 그림 내부의 수치·점 이름·함수식은 그림의 일부이며 preserve_boxes로 복원하지 마세요.
7. 외부 본문·수식·표와 그림이 한 검출 박스에 섞여 있어도 본문 전체를 가리지 마세요.
   실제 도형 범위로 좁혀 별도 그룹을 지정하세요. 본문 중 작은 그림도 생략하지 마세요.
8. mask_boxes와 preserve_boxes는 겹치면 안 됩니다. 혼합 상자의 글·수식을 지우지 마세요.
   content=mixed인 그룹은 보존할 영역을 반드시 preserve_boxes에 지정하세요.
9. 분리가 불명확하면 추측한 좌표 대신 status=needs_review와 issues에 이유를 남기세요.
   내용이 명확한 경우만 status=ready입니다. 도형이 없는 사진은 groups=[]입니다.

JSON 객체만 출력하세요:
{"status":"ready","groups":[{"kind":"figure","content":"visual","label":"오른쪽 원기둥",
"bbox":[600,100,980,650],"mask_boxes":[[600,100,980,650]],"preserve_boxes":[]}],"issues":[]}
"""


def image_digest(image):
    with BytesIO() as output:
        image.save(output, "PNG")
        return sha256(output.getvalue()).hexdigest(), output.getvalue()


def _inside(outer, inner):
    return outer[0] <= inner[0] < inner[2] <= outer[2] and outer[1] <= inner[1] < inner[3] <= outer[3]


def _overlaps(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def _normalized_box(value, size, *, inward=False):
    if (not isinstance(value, list) or len(value) != 4
            or any(type(v) is not int for v in value)
            or not _inside([0, 0, 1000, 1000], value)):
        raise ValueError("도형 분리 좌표가 올바르지 않습니다.")
    width, height = size
    lower, upper = (math.ceil, math.floor) if inward else (math.floor, math.ceil)
    box = [lower(value[0]*width/1000), lower(value[1]*height/1000),
           upper(value[2]*width/1000), upper(value[3]*height/1000)]
    if box[0] >= box[2] or box[1] >= box[3]:
        raise ValueError("그림 분리 영역이 너무 작습니다. 원본에서 확인해 주세요.")
    return box


def validate_routing(plan, *, image_size, source_sha256=None):
    """Validate server-produced pixel metadata again before masking or cropping."""
    if (not isinstance(plan, dict) or plan.get("schema_version") != SCHEMA
            or plan.get("status") != "ready" or plan.get("image_size") != list(image_size)
            or source_sha256 is not None and plan.get("source_sha256") != source_sha256):
        raise ValueError("그림 분리 결과가 원본 사진과 일치하지 않습니다.")
    groups = plan.get("groups")
    if not isinstance(groups, list) or len(groups) > 32:
        raise ValueError("그림 묶음 목록을 확인해 주세요.")
    bounds = [0, 0, *image_size]
    ids, masks, protected = set(), [], []
    for index, group in enumerate(groups):
        if not isinstance(group, dict) or group.get("id") != f"routed-{index+1:03d}" or group.get("id") in ids:
            raise ValueError("그림 묶음 ID가 올바르지 않습니다.")
        ids.add(group["id"])
        if group.get("kind") not in {"figure", "graph", "example", "choices"} or group.get("content") not in {"visual", "mixed"}:
            raise ValueError("그림 묶음의 종류를 확인해 주세요.")
        boxes = [group.get("bbox")]
        for name in ("mask_boxes", "preserve_boxes"):
            if not isinstance(group.get(name), list) or len(group[name]) > 64:
                raise ValueError("그림 가림·보존 좌표 목록을 확인해 주세요.")
            boxes.extend(group[name])
        for box in boxes:
            if not isinstance(box, list) or len(box) != 4 or any(type(v) is not int for v in box) or not _inside(bounds, box):
                raise ValueError("그림 분리 좌표가 사진 범위를 벗어났습니다.")
        if not group["mask_boxes"] or any(not _inside(group["bbox"], b) for b in boxes[1:]):
            raise ValueError("그림 가림·보존 영역은 해당 묶음 안에 있어야 합니다.")
        if group["content"] == "visual" and (group["mask_boxes"] != [group["bbox"]] or group["preserve_boxes"]):
            raise ValueError("순수 그림 묶음은 번호·치수·표식을 포함해 전체를 가려야 합니다.")
        if group["content"] == "mixed" and not group["preserve_boxes"]:
            raise ValueError("혼합 보기에는 보존할 글·수식 영역이 필요합니다.")
        masks.extend(group["mask_boxes"])
        protected.extend(group["preserve_boxes"])
    if any(_overlaps(mask, box) for mask in masks for box in protected):
        raise ValueError("도형 가림 영역이 보존할 글·수식·표와 겹칩니다. 범위를 다시 확인해 주세요.")
    return plan


class VisualRegionRouter:
    def __init__(self, client_factory=None):
        self.client_factory = client_factory
        self._cache = None
        self.last_failure = None
        self._attempt = None

    def plan(self, image, detection):
        digest, content = image_digest(image)
        if self._cache is not None and self._cache.get("source_sha256") == digest:
            return validate_routing(self._cache, image_size=image.size, source_sha256=digest)
        if self.last_failure is not None and self.last_failure['source_sha256'] == digest:
            raise ValueError(self.last_failure['message'])
        self._attempt = {'schema_version': SCHEMA, 'source_sha256': digest,
                         'image_size': list(image.size), 'status': 'needs_review'}
        try:
            self._cache = self._build_plan(image, detection, digest, content)
        except (ValueError, TypeError, KeyError, RuntimeError) as error:
            self.last_failure = {**self._attempt, 'message': str(error)}
            raise ValueError(str(error)) from error
        self.last_failure = None
        return self._cache

    def _build_plan(self, image, detection, digest, content):
        base = {"schema_version": SCHEMA, "status": "ready", "image_size": list(image.size),
                "source_sha256": digest, "groups": [], "issues": [], "content_accuracy_verified": False}
        if not detection or detection.get("status") not in {"detected", "not_detected"}:
            raise ValueError("도형을 가릴 범위를 확인하지 못했습니다. 영역 검출 설정을 확인해 주세요.")
        regions = ((detection or {}).get("layout") or {}).get("regions", [])
        candidates = [r for r in regions if r["kind"] in {"figure", "graph", "unknown"}]
        if not candidates:
            self._cache = {**base, "method": "layout_no_visual_candidate"}
            return self._cache
        from .terra import MODEL, TerraVisionClient
        from .visual_preparation import prepare_image_visual
        hints = [{"kind": r["kind"], "bbox_px": r["bbox"]} for r in candidates]
        bundle = prepare_image_visual(content)
        bundle = replace(bundle, prompt=PROMPT + "\n원본 크기(px): " + str(list(image.size))
                         + "\n검출 후보(픽셀 좌표, 정답 아님): " + json.dumps(hints))
        raw = (self.client_factory or TerraVisionClient.from_env)().analyze(bundle)
        self._attempt.update(raw_response=raw, prepared_input=bundle.manifest)
        if not isinstance(raw, dict) or raw.get("model") != MODEL or raw.get("status") != "completed":
            raise ValueError("Terra가 그림 분리를 완료하지 못했습니다. 본문을 가리기 전에 중단했습니다.")
        text = raw.get("text", "").strip()
        if text.startswith("```json") and text.endswith("```"):
            text = text[7:-3].strip()
        data = json.loads(text)
        if not isinstance(data, dict) or data.get("status") != "ready":
            raise ValueError("보기·선택지의 글과 도형을 구분하지 못했습니다. 원본에서 범위를 확인해 주세요.")
        groups = data.get("groups")
        if not isinstance(groups, list) or len(groups) > 32:
            raise ValueError("Terra 그림 묶음 목록을 확인해 주세요.")
        parsed = []
        for index, group in enumerate(groups):
            if not isinstance(group, dict):
                raise ValueError("그림 묶음은 객체여야 합니다.")
            for name in ('mask_boxes', 'preserve_boxes'):
                if not isinstance(group.get(name), list) or len(group[name]) > 64:
                    raise ValueError("그림 가림·보존 좌표 목록을 확인해 주세요.")
            parsed.append({"id": f"routed-{index+1:03d}", "kind": group.get("kind"),
                           "content": group.get("content"), "label": str(group.get("label", ""))[:120],
                           "bbox": _normalized_box(group.get("bbox"), image.size),
                           "mask_boxes": [_normalized_box(b, image.size, inward=group.get('content') == 'mixed')
                                          for b in group['mask_boxes']],
                           "preserve_boxes": [_normalized_box(b, image.size) for b in group.get("preserve_boxes", [])]})
        plan = {**base, "method": "terra_container_routing", "groups": parsed, "raw_response": raw,
                "prepared_input": bundle.manifest}
        self._cache = validate_routing(plan, image_size=image.size, source_sha256=digest)
        return self._cache


def mask_qwen_image(source, plan):
    digest, _ = image_digest(source)
    validate_routing(plan, image_size=source.size, source_sha256=digest)
    image = source.copy()
    for group in plan["groups"]:
        for box in group["mask_boxes"]:
            image.paste("white", tuple(box))
    return image
