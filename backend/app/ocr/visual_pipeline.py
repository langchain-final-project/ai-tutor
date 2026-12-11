"""Read cropped visuals once after Qwen selection; assemble and check offline."""

from copy import deepcopy
import re

from .terra import MODEL, TerraVisionClient, TerraVisionError
from .visual_preparation import prepare_problem_visual
from .visual_validation import body_conditions_from_text, parse_reading, validate_visual_reading


def visual_task(text, kind):
    # Select observation instructions locally; never solve or rewrite the body.
    if kind == "table":
        return "table"
    if "수직선" in text:
        return "number_line"
    if "작도" in text:
        return "construction"
    if "산점도" in text or "상관관계" in text:
        return "scatterplot"
    if kind == "graph" or re.search(r"(?:이차|일차|비례)함수|좌표평면|포물선", text):
        return "function_graph"
    return "geometry"


def question_from_text(text):
    """Retain a literal question clause, never invent or solve a target."""
    before_choices = re.split(r"[①②③④⑤]|\[사진에서 확인한 조건\]", text, maxsplit=1)[0]
    clauses = re.split(r"(?<=[.!?。])\s+|\n+", before_choices)
    matches = [s.strip() for s in clauses if re.search(r"구하|고르|고른|말하|나타내|몇|무엇|어느|[?？]", s)]
    return {"text": "\n".join(matches) if matches else None, "targets": matches,
            "status": "candidate" if matches else "needs_review",
            "source": "problem_text", "content_accuracy_verified": False}


def assemble_visual_package(package):
    """Recompute checks for the CURRENT body without changing any raw response."""
    result = {**package}
    text = result["problem_text"]
    body = body_conditions_from_text(text)
    result.update({"body_facts": body, "question": question_from_text(text)})
    if "visual_readings" not in package:
        return result  # Previously saved packages remain compatible.
    issues, facts, readings = [], [], []
    content_type = 'uncertain'
    text_only = False
    routing = package.get('visual_routing')
    if (routing is not None and routing.get('status') == 'ready'
            and routing.get('method') == 'terra_container_routing' and not routing['groups']):
        content_type = 'text_only'
        text_only = not package.get('text_transcription_uncertain')
    if result["question"]["text"] is None:
        issues.append({"code": "question_target_unresolved", "severity": "review",
                       "message": "구할 대상을 자동으로 분리하지 못했습니다. 본문에서 확인하세요."})
    for reading in package["visual_readings"]:
        item = deepcopy(reading)
        asset_id = item["asset_id"]
        issues.extend({**warning, "asset_id": asset_id, "severity": "review"}
                      for warning in item.get("prepared_input", {}).get("warnings", []))
        if item.get("status") == "completed":
            raw = item["raw_response"].get("text", "")
            report = validate_visual_reading({"body_facts": body}, raw, image_manifest=item.get("prepared_input"))
            item["validation"] = report
            issues.extend({**issue, "asset_id": asset_id} for issue in report["issues"])
            try:
                parsed = parse_reading(raw)
            except (ValueError, TypeError, KeyError, IndexError):
                parsed = {}
            item["unreadable"] = parsed.get("unreadable", [])
            if item.get('scope') == 'problem_overview':
                content_type = parsed.get('content_type', 'uncertain')
                if content_type not in {'text_only', 'visual', 'mixed', 'uncertain'}:
                    content_type = 'uncertain'
                text_only = (content_type == 'text_only' and parsed.get('visual_facts') == []
                             and parsed.get('unreadable') == [] and report['status'] == 'no_rule_conflict_detected'
                             and not package.get('text_transcription_uncertain')
                             and not re.search(r'\[그림(?:\s*[:：][^\]]*)?\]', text))
            for fact in parsed.get("visual_facts", []) if isinstance(parsed.get("visual_facts"), list) else []:
                # Preserve raw facts in raw_response; only bind the local crop ID here.
                if isinstance(fact, dict) and fact.get("asset_id") == "figure-1":
                    facts.append({**fact, "asset_id": asset_id})
                else:
                    facts.append(deepcopy(fact))
                    issues.append({"code": "invalid_asset_reference", "asset_id": asset_id,
                                   "severity": "error", "message": "그림 조건의 이미지 ID를 확인하세요."})
        else:
            issues.append({"code": item.get("error_code", "visual_not_read"), "asset_id": asset_id,
                           "severity": "review", "message": item.get("message", "그림을 읽지 못했습니다.")})
        readings.append(item)
    if routing is not None and routing.get('groups') and text_only:
        # A later empty observation must not discard already-routed numbered figures.
        text_only, content_type = False, 'uncertain'
        issues.append({'code': 'routing_observation_conflict', 'severity': 'review',
                       'message': '분리된 그림 묶음과 관찰 결과가 다릅니다. 원본 그림을 보존했으니 확인해 주세요.'})
    if package["status"] == "source_only":
        issues.append({"code": "visual_layout_unavailable", "severity": "review",
                       "message": "그림 영역을 확보하지 못했습니다. 원본에서 누락 여부를 확인하세요."})
    has_visuals = (not text_only and (any(v["kind"] in {"figure", "graph"} for v in package.get("visuals", []))
                   or bool(package["visual_readings"]) or package["status"] == "source_only"))
    result.update({
        "visual_readings": readings, "visual_facts": facts,
        "visual_content_assessment": {'content_type': content_type,
                                      'source': 'terra_observation' if readings else 'no_visual_observation',
                                      'vision_input_required': not text_only,
                                      'content_accuracy_verified': False},
        "vision_input_required": not text_only,
        "visual_review_status": "needs_review" if has_visuals else "not_applicable",
        "validation": {"schema_version": "visual-validation-v1",
                       "status": "needs_review" if issues else "no_rule_conflict_detected",
                       "issues": issues, "fact_count": len(facts), "api_calls": 0,
                       "content_accuracy_verified": False, "requires_visual_review": has_visuals,
                       "solver_ready": False, "auto_approved_fact_indices": []},
        "solver_policy": {"allow_unverified_visual_facts": False, "allow_uncertain_facts": False,
                          "human_visual_confirmation_required": has_visuals},
        "validation_limits": ["본문에서 명시적으로 추출 가능한 함수식·각도·길이·조사 인원만 대조합니다.",
                              "그림의 모든 조건을 빠짐없이 읽었는지와 기하 관계의 진위는 보증하지 않습니다."],
    })
    return result


def read_problem_visuals(content, result, *, package_id, client_factory=None, on_asset=None):
    """content is the selected problem image BEFORE rotation; no DB transactions."""
    from .problem_package import build_problem_package
    from .text_structure import needs_visual_reading

    package = build_problem_package(content, {**result, "selected_region": None}, package_id=package_id)
    readings = []
    if needs_visual_reading(result, package):
        asset_id = 'source'
        kind = 'graph' if any(v['kind'] == 'graph' for v in package['visuals']) else 'figure'
        task = visual_task(result['text'], kind)
        record = {'asset_id': asset_id, 'scope': 'problem_overview', 'task': task,
                  'provider': 'terra', 'model': MODEL,
                  'covered_asset_ids': [v['asset_id'] for v in package['visuals']]}
        if on_asset:
            on_asset(asset_id)
        try:
            bundle = prepare_problem_visual(content, package, task=task)
            record["prepared_input"] = bundle.manifest
            client = (client_factory or TerraVisionClient.from_env)()
            raw = client.analyze(bundle)
            record["raw_response"] = raw
            if raw.get("model") != MODEL or raw.get("status") != "completed" or not raw.get("text", "").strip():
                record.update(status="needs_review", error_code="incomplete_visual_reading",
                              message="Terra가 그림 판독을 완료하지 못했습니다. 원본에서 확인하세요.")
            else:
                record["status"] = "completed"
        except (TerraVisionError, ValueError) as error:
            record.update(status="needs_review", error_code="visual_reading_failed", message=str(error))
        except Exception:
            # A malformed provider reply must never discard a successful Qwen body.
            record.update(status="needs_review", error_code="visual_reading_failed",
                          message="그림 판독 처리에 실패했습니다. 본문은 보존했으니 원본 그림을 확인하세요.")
        readings.append(record)
    return {**result, "visual_readings": readings}
