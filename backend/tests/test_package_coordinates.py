from copy import deepcopy
from io import BytesIO
import json
from zipfile import ZipFile

from PIL import Image
import pytest

from app.ocr.problem_package import build_problem_package, package_archive, problem_input


def fixture():
    out=BytesIO()
    with Image.new("RGB", (200,120), "red") as im: im.save(out,"PNG")
    content=out.getvalue()
    result={"status":"needs_review","text":"도형에서 길이를 구하여라.","rotation_ccw":90,
        "selected_region":{"coordinate_space":"exif_transposed","image_size":[200,120],"bbox":[20,10,180,110]},
        "layout_detection":{"status":"detected","layout":{"image_size":[100,160],"regions":[
            {"id":"drawing","kind":"figure","bbox":[10,20,70,100],"reading_order":0}]}}}
    return content,result


def test_export_coordinates_use_selected_rotated_image_and_match_actual_png():
    content,result=fixture()
    package=build_problem_package(content,result,package_id="coordinates")
    with ZipFile(BytesIO(package_archive(content,package))) as archive:
        data=json.loads(archive.read("problem.json"))
        assert set(archive.namelist()) == {"problem.json","figure-1.png"}
        source=data["source_image"]
        assert source["size_px"] == [100,160]
        assert source["coordinate_space"] == "ocr_image"
        assert source["origin"] == "top_left" and source["right_bottom_exclusive"] is True
        assert source["sha256"] == package["assets"][0]["sha256"]
        assert source["image_ref"] == 'figure-1.png'
        visual,=data["visuals"]
        assert visual["bbox_px"] == [0,0,100,160]
        assert visual["size_px"] == [100,160] and visual["source_image_id"] == "source"
        with Image.open(BytesIO(archive.read(visual["image_ref"]))) as crop:
            assert list(crop.size) == visual["size_px"]


@pytest.mark.parametrize("has_region",[True,False])
def test_evidence_coordinates_are_relative_to_exported_crop_or_explicitly_missing(has_region):
    content,result=fixture()
    fact={"asset_id":"figure-1","kind":"segment_length","target":"CD","value":"6","unit":None,
          "status":"candidate","evidence":"印刷된 6"}
    if has_region:fact["evidence_region"]={"image_id":"figure-1-detail-1","bbox":[0,0,1000,1000]}
    result["visual_readings"]=[{"asset_id":"visual-001","status":"completed","model":"gpt-6.1-terra",
        "prepared_input":{"source_image_size":[60,80],"images":[
            {"image_id":"figure-1-detail-1","source_bbox":[20,10,60,80]}]},
        "raw_response":{"text":json.dumps({"body_facts":[],"question_target":None,"visual_facts":[fact],"unreadable":[]})}}]
    package=build_problem_package(content,result,package_id="evidence")
    data=problem_input(package)
    condition,=data["visual_conditions"]
    if has_region:
        assert condition["evidence_region_status"] == "available"
        region=condition["evidence_region"]
        assert region["image_id"] == data["visuals"][0]["id"]
        assert region["bbox_px"] == pytest.approx([30,30,70,100])
        assert region["bbox"] == pytest.approx([.3,30/160,.7,100/160])
    else:
        assert condition["evidence_region"] is None
        assert condition["evidence_region_status"] == "needs_review"


def test_missing_reference_size_and_out_of_bounds_crop_cannot_be_exported():
    content,result=fixture()
    package=build_problem_package(content,result,package_id="bad")
    bad=deepcopy(package);bad["coordinate_space"]["image_size"]=None
    with pytest.raises(ValueError):problem_input(bad)
    bad=deepcopy(package);bad["assets"][1]["bbox"]=[0,0,999,999]
    with pytest.raises(ValueError):problem_input(bad)
