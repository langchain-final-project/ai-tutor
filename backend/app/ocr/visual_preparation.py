"""Local PDF rendering and lossless visual crops. No network or model imports."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path

from PIL import Image

from .images import open_image
from .visual_prompts import visual_prompt

MAX_PIXELS = 20_000_000


def _png(image):
    with BytesIO() as out:
        image.save(out, "PNG")
        return out.getvalue()


def _box(box, width, height):
    if (len(box) != 4 or any(isinstance(v, bool) or not isinstance(v, (int, float))
                            or not math.isfinite(v) for v in box)
            or not 0 <= box[0] < box[2] <= width or not 0 <= box[1] < box[3] <= height):
        raise ValueError("영역 좌표는 왼쪽 위 기준 [left, top, right, bottom]이며 원본 안에 있어야 합니다.")
    return tuple(box)


@dataclass(frozen=True)
class PreparedVisual:
    manifest: dict
    images: tuple[bytes, ...]
    prompt: str


def prepare_image_visual(content: bytes, *, task="geometry", detail_boxes=None, source=None):
    """Keep the full crop and native-pixel detail crops. Never upscale lost detail."""
    source = source or {"kind": "image", "sha256": sha256(content).hexdigest()}
    with open_image(content) as image:
        width, height = image.size
        if width * height > MAX_PIXELS:
            raise ValueError("그림이 너무 큽니다. 더 작은 영역을 지정하세요.")
        warnings = []
        if min(width, height) < 200:
            warnings.append({"code": "small_source", "message": "작은 원본입니다. PDF에서 그림을 더 크게 추출하세요. 단순 확대는 세부 정보를 복원하지 않습니다."})
        if detail_boxes is None:
            # A whole view will be reduced by providers; overlapping tiles retain native detail.
            if max(width, height) > 900:
                half_w, half_h = math.ceil(width * .6), math.ceil(height * .6)
                detail_boxes = [(0, 0, half_w, half_h), (width-half_w, 0, width, half_h),
                                (0, height-half_h, half_w, height), (width-half_w, height-half_h, width, height)]
            else:
                detail_boxes = []
        if len(detail_boxes) > 4:
            raise ValueError("세부 영역은 최대 4개입니다.")
        records, contents = [], []
        boxes = [(0, 0, width, height)] + [tuple(map(int, _box(b, width, height))) for b in detail_boxes]
        for index, box in enumerate(boxes):
            _box(box, width, height)
            with image.crop(box) as crop:
                # This cap is explicit; details are cropped before the full view is reduced.
                crop.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
                data = _png(crop)
                image_id = "figure-1" if index == 0 else f"figure-1-detail-{index}"
                records.append({"image_id": image_id, "path": f"images/{image_id}.png",
                                "source_bbox": list(box), "image_size": list(crop.size),
                                "sha256": sha256(data).hexdigest(), "upscaled": False})
                contents.append(data)
        manifest = {"schema_version": "prepared-visual-v1", "task": task, "source": source,
                    "source_image_size": [width, height], "coordinate_space": "source_crop_pixels_top_left",
                    "images": records, "warnings": warnings, "api_calls": 0,
                    "content_accuracy_verified": False}
        return PreparedVisual(manifest, tuple(contents), visual_prompt(task, [r["image_id"] for r in records]))


def prepare_pdf_visual(path, *, page_number, bbox, task="geometry", dpi=300, detail_boxes=None):
    """bbox is in PDF points from the displayed page's top left; page_number is 1 based."""
    if isinstance(dpi, bool) or not isinstance(dpi, (int, float)) or not math.isfinite(dpi) or not 72 <= dpi <= 600:
        raise ValueError("DPI는 72~600 범위여야 합니다.")
    if type(page_number) is not int or page_number < 1:
        raise ValueError("PDF 페이지 번호는 1부터 시작합니다.")
    try:
        import pypdfium2 as pdfium
    except ImportError:
        raise ValueError("pypdfium2가 있는 API Python 환경으로 실행하세요.") from None
    path = Path(path)
    with pdfium.PdfDocument(str(path)) as document:
        if page_number > len(document):
            raise ValueError("PDF 페이지 범위를 벗어났습니다.")
        page = document[page_number - 1]
        try:
            width, height = page.get_size()
            left, top, right, bottom = _box(bbox, width, height)
            scale = dpi / 72
            if math.ceil((right-left)*scale) * math.ceil((bottom-top)*scale) > MAX_PIXELS:
                raise ValueError("렌더링 영역이 너무 큽니다. 영역이나 DPI를 줄이세요.")
            bitmap = page.render(scale=scale, crop=(left, height-bottom, width-right, top))
            try:
                image = bitmap.to_pil()
                try:
                    content = _png(image)
                finally:
                    image.close()
            finally:
                bitmap.close()
        finally:
            page.close()
    return prepare_image_visual(content, task=task, detail_boxes=detail_boxes,
                                source={"kind": "pdf", "filename": path.name, "page_number": page_number,
                                        "bbox_pdf_points_top_left": list(bbox), "dpi": dpi})


def prepare_problem_visual(content, package, *, task):
    """Use the solver's overview/details in ONE OCR observation request.

    Unlike the standalone experiment helper, do not automatically tile every
    900px crop. Existing detections supply details only for large originals.
    """
    from .problem_package import solver_images
    from .visual_prompts import problem_overview_prompt

    images = solver_images(content, package)
    width, height = package['coordinate_space']['image_size']
    records, contents = [], []
    for index, image in enumerate(images):
        box = image['bbox_in_overview']
        source_box = [round(box[0]*width), round(box[1]*height),
                      round(box[2]*width), round(box[3]*height)]
        image_id = 'figure-1' if index == 0 else f'figure-1-detail-{index}'
        records.append({'image_id': image_id, 'path': f'images/{image_id}.png',
                        'source_bbox': source_box, 'image_size': [source_box[2]-source_box[0], source_box[3]-source_box[1]],
                        'sha256': image['sha256'], 'upscaled': False})
        contents.append(image['data'])
    manifest = {'schema_version': 'prepared-visual-v1', 'task': task,
                'source': {'kind': 'problem_overview', 'sha256': package['assets'][0]['sha256']},
                'source_image_size': [width, height], 'coordinate_space': 'source_crop_pixels_top_left',
                'images': records, 'warnings': [], 'api_calls': 0, 'content_accuracy_verified': False}
    if min(width, height) < 200:
        manifest['warnings'].append({'code': 'small_source',
            'message': '작은 원본입니다. 단순 확대는 세부 정보를 복원하지 않습니다. 원본에서 확인하세요.'})
    prompt = problem_overview_prompt(task, [r['image_id'] for r in records])
    routing = package.get('visual_routing')
    if routing is not None:
        groups = {g['id']: g for g in routing['groups']}
        containers = [{'image_id': records[i]['image_id'], 'kind': groups[image['id']]['kind'],
                       'label': groups[image['id']]['label'], 'content': groups[image['id']]['content']}
                      for i, image in enumerate(images) if image['id'] in groups]
        manifest['routing_groups'] = containers
        prompt += '\n다음 세부 이미지는 원본의 보기/선택지/도형 묶음 전체입니다: ' + json.dumps(containers, ensure_ascii=False)
        prompt += ('\nㄱ·ㄴ·선택지 번호와 해당 그림의 대응을 유지하세요. 혼합 보기의 글·수식은 그림과의 연결을'
                   ' 확인하는 문맥이며 Qwen 본문을 덮어쓰지 마세요. 도형 내부의 치수·단위·점선·축 눈금은 생략하지 마세요.')
    return PreparedVisual(manifest, tuple(contents), prompt)


def write_prepared_visual(bundle, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    (output / "images").mkdir()
    for record, content in zip(bundle.manifest["images"], bundle.images):
        (output / record["path"]).write_bytes(content)
    (output / "manifest.json").write_text(json.dumps(bundle.manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "prompt.txt").write_text(bundle.prompt, encoding="utf-8")


def draft_vision_request(bundle, provider):
    """Return a request draft, without credentials, token counting or HTTP requests."""
    import base64
    if provider not in {"terra", "claude"}:
        raise ValueError("provider는 terra 또는 claude여야 합니다.")
    parts = []
    for record, content in zip(bundle.manifest["images"], bundle.images):
        encoded = base64.b64encode(content).decode("ascii")
        if provider == "terra":
            parts.extend([{"type": "input_text", "text": record["image_id"]},
                          {"type": "input_image", "image_url": "data:image/png;base64,"+encoded, "detail": "high"}])
        else:
            parts.extend([{"type": "text", "text": record["image_id"]},
                          {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": encoded}}])
    if provider == "terra":
        parts.append({"type": "input_text", "text": bundle.prompt})
        return {"model": "gpt-6.1-terra", "input": [{"role": "user", "content": parts}],
                "max_output_tokens": 8192, "reasoning": {"effort": "medium"}, "store": False, "service_tier": "default"}
    parts.append({"type": "text", "text": bundle.prompt})
    return {"model": "claude-sonnet-5-5", "messages": [{"role": "user", "content": parts}],
            "max_tokens": 4096, "stream": False, "thinking": {"type": "between_tools"}, "output_config": {"effort": "medium"}}
