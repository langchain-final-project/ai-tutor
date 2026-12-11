from io import BytesIO
from contextlib import contextmanager
from PIL import Image
from app.ocr.trained import TextImageOCRPipeline
from app.ocr.visual_pipeline import read_problem_visuals
from app.ocr.problem_package import build_problem_package, problem_input
from app.ocr.visual_routing import VisualRegionRouter


def test_qwen_sees_table_pixels_and_keeps_cells_in_text_and_json():
    with Image.new("RGB", (120, 80), "red") as image:
        out=BytesIO(); image.save(out,"PNG"); content=out.getvalue()
    class Layout:
        def detect(self, _):
            return {"status":"detected", "layout":{"image_size":[120,80],"regions":[
                {"id":"tbl","kind":"table","bbox":[0,0,60,80],"reading_order":0},
                {"id":"fig","kind":"figure","bbox":[0,0,120,80],"reading_order":1}]}}
    class Backend:
        @contextmanager
        def connect(self): yield self
        def stream(self, image, prompt, max_tokens):
            with Image.open(BytesIO(image)) as im:
                assert im.getpixel((20,20)) == (255,0,0)
                assert im.getpixel((90,20)) == (255,255,255)
            assert "본문·수식·선택지·표" in prompt
            yield {"type":"complete", "finish_reason":"stop", "text":
                "[본문과 선택지]\n표를 보고 값을 구하여라.\n[표]\n항목 | 값\nA | 12\nB | [빈칸]\n"
                "[그림에 표시된 정보]\n임의의 각도\n[판독 불가]\n없음"}
    class RoutingClient:
        def analyze(self, _):
            import json
            from app.ocr.terra import MODEL
            return {'model': MODEL, 'status': 'completed', 'text': json.dumps({
                'status': 'ready', 'groups': [{'kind': 'example', 'content': 'mixed', 'label': '표와 그림',
                    'bbox': [0, 0, 1000, 1000], 'mask_boxes': [[500, 0, 1000, 1000]],
                    'preserve_boxes': [[0, 0, 500, 1000]]}], 'issues': []})}
    result=TextImageOCRPipeline(Backend(),layout_detector=Layout(),
                               visual_router=VisualRegionRouter(RoutingClient)).recognize(content)
    assert result["status"] == "needs_review"
    assert "A | 12" in result["text"] and "B | [빈칸]" in result["text"]
    assert "임의의 각도" not in result["text"]
    pack=build_problem_package(content,result,package_id="table")
    assert "A | 12" in problem_input(pack)["problem_text"]


def test_table_only_problem_never_constructs_terra_client():
    import pytest
    with Image.new("RGB",(120,80),"white") as image:
        out=BytesIO();image.save(out,"PNG");content=out.getvalue()
    result={"status":"needs_review","text":"표에서 합을 구하여라.\n[표]\nA | 12", "rotation_ccw":0,
        "layout_detection":{"status":"detected","layout":{"image_size":[120,80],"regions":[
            {"id":"tbl","kind":"table","bbox":[0,0,120,80],"reading_order":0}]}}}
    def forbidden():pytest.fail("Terra must not read a table")
    enriched=read_problem_visuals(content,result,package_id="one",client_factory=forbidden)
    assert enriched["visual_readings"] == []
    pack=build_problem_package(content,enriched,package_id="one")
    assert pack["visual_review_status"] == "not_applicable"
    assert problem_input(pack)["visual_condition_extraction"]["status"] == "not_applicable"


def test_historical_terra_table_reading_is_retained_without_a_new_call():
    import json
    with Image.new("RGB",(120,80),"white") as image:
        out=BytesIO();image.save(out,"PNG");content=out.getvalue()
    result={"status":"needs_review","text":"표에서 값을 구하여라.","rotation_ccw":0,
        "layout_detection":{"status":"detected","layout":{"image_size":[120,80],"regions":[
            {"id":"tbl","kind":"table","bbox":[0,0,120,80],"reading_order":0}]}},
        "visual_readings":[{"asset_id":"visual-001","status":"completed","model":"gpt-6.1-terra",
            "raw_response":{"text":json.dumps({"body_facts":[],"question_target":None,"unreadable":[],"visual_facts":[
                {"asset_id":"figure-1","kind":"table_cell","target":"A","value":"12","unit":None,
                 "status":"candidate","evidence":"인쇄된 셀 값"}]})}}]}
    pack=build_problem_package(content,result,package_id="old")
    assert pack["visual_review_status"] == "needs_review"
    assert problem_input(pack)["visual_conditions"][0]["value"] == "12"
