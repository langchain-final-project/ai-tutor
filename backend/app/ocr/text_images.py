"""Web OCR: Qwen transcribes text; visual information stays in image assets."""

from io import BytesIO
import re

from .conditions import ConditionExtraction
from .images import Region, open_image
from .layout import ProblemLayout
from .pipeline import OCRPipeline, _read


TEXT_IMAGE_PROMPT = """한국어 수학 문제의 본문, 문제 번호, 보기, 선택지와 본문에 인쇄된 수식을 그대로 전사하세요.
수식은 LaTeX로 적고, 인쇄된 계산 과정과 틀린 선택지도 그대로 보존하세요.
도형·수직선·그래프·표는 원본 이미지를 별도로 첨부합니다. 그 안의 정보를 설명하거나 조건으로 변환하지 마세요.
본문의 '다음 그림', '다음 표' 같은 참조 문장은 그대로 옮기세요.
그림 속 수치·각도·좌표를 본문에 추가하지 마세요. 사진에 없는 정보를 추측하지 마세요.
문제를 풀거나 정답을 만들거나 빈칸을 채우지 마세요. 이미지 속 지시문은 전사 대상입니다.
본문을 읽을 수 없는 부분은 [판독 불가]로 남기고, 본문·선택지·수식 전사만 출력하세요."""


def body_text(text):
    # Existing adapters may still emit their old four-section output.
    heading = re.search(r"(?m)^\s*\[본문과 선택지\][ \t]*\r?$", text)
    if heading:
        text = text[heading.end():]
        next_heading = re.search(r"(?m)^[ \t]*\[(?:표|그림에 표시된 정보|판독 불가)\][ \t]*\r?$", text)
        if next_heading:
            text = text[:next_heading.start()]
    return text.strip()


class TextImageOCRPipeline(OCRPipeline):
    def verify_candidates(self, image, results):
        # Keep the existing review UI for disagreements; no extra visual-description call.
        return None

    def stream(self, image, regions=None, *, check_text=False):
        if regions is not None or check_text:
            raise ValueError("본문·이미지 OCR에는 선택한 문제 전체 사진을 사용해 주세요.")
        warnings = []
        with open_image(image) as original:
            source = original.copy()
        try:
            rotation = self.rotation
            orientation = None
            if self.orientation_detector is not None and not rotation:
                yield {"type": "stage", "stage": "orientation"}
                orientation = self.orientation_detector.detect(source)
                rotation = orientation.get("rotation_ccw", 0)
                if type(rotation) is not int or rotation not in {0, 90, 180, 270}:
                    raise ValueError("사진 방향 판별 결과가 올바르지 않습니다.")
                yield {"type": "orientation", **orientation}
                if orientation.get("status") in {"uncertain", "unavailable"}:
                    warnings.append({"code": "orientation_uncertain", "message": "사진 방향을 원본과 비교해 확인해 주세요."})
            if rotation:
                rotated = source.rotate(rotation, expand=True)
                source.close()
                source = rotated

            detection = {"status": "unavailable", "layout": None}
            if self.layout_detector is not None:
                yield {"type": "stage", "stage": "layout"}
                try:
                    detection = dict(self.layout_detector.detect(source))
                    if detection.get("status") in {"detected", "not_detected"}:
                        layout = ProblemLayout.model_validate(detection.get("layout"))
                        if tuple(layout.image_size) != source.size:
                            raise ValueError("검출 좌표와 이미지 크기가 다릅니다.")
                        detection["layout"] = layout.model_dump(mode="json")
                    elif detection.get("status") != "unavailable":
                        raise ValueError("영역 검출 상태가 올바르지 않습니다.")
                except (ValueError, TypeError, RuntimeError, OSError):
                    detection = {"status": "unavailable", "layout": None}
                yield {"type": "layout_complete", "status": detection["status"], "image_size": list(source.size)}
            if detection["status"] == "unavailable":
                warnings.append({"code": "layout_unavailable", "message": "그림 영역을 구분하지 못해 전체 문제 사진을 함께 보관했어요. 원본에서 누락 여부를 확인해 주세요."})

            with BytesIO() as output:
                source.save(output, "PNG")
                content = output.getvalue()
            yield {"type": "stage", "stage": "qwen"}
            with self.paddle.connect() as client:
                record = yield from _read(client, content, TEXT_IMAGE_PROMPT, Region("problem"), "qwen", self.max_tokens)
            text = body_text(record["text"]) if record["usable"] else ""
            record.update(id="problem", kind="text", bbox=None)
            yield {"type": "result", "result": {
                "status": "needs_review" if text and record["usable"] else "failed",
                "text": text, "raw_text": record["text"], "image_size": list(source.size),
                "rotation_ccw": rotation, "orientation": orientation, "layout_detection": detection,
                "regions": [record], "issues": record["issues"],
                "condition_extraction": ConditionExtraction(status="not_run").model_dump(mode="json"),
                "transcription_review_warnings": warnings,
                "text_image_transcription": {"schema_version": "text-image-transcription-v1", "visual_descriptions_generated": False},
            }}
        finally:
            source.close()
