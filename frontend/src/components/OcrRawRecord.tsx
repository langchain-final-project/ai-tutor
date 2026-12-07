import type { OcrSource } from "../types/adminOcrDocument";
import { useMemo } from "react";
import { modelTranscriptions } from "../utils/adminOcrDocument";

export function OcrRawRecord({ record, selected }: { record: OcrSource; selected: boolean }) {
  const transcriptions = useMemo(() => modelTranscriptions(record.raw_response_json), [record.raw_response_json]);
  function download() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(record, null, 2)], { type: "application/json;charset=utf-8" }));
    const anchor = window.document.createElement("a");
    anchor.href = url; anchor.download = `ocr-${record.id}.json`; anchor.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 0);
  }
  return <details className="admin-ocr-raw-record">
    <summary>OCR #{record.id} · {record.model_name} · {record.status === "failed" ? "실패" : "전사 완료"}{selected ? " · 현재 교정 기준" : ""}</summary>
    <p className="admin-ocr-meta">{record.pipeline_version} · {record.created_at}</p>
    <button type="button" onClick={download}>이 실행의 전체 저장 데이터 내려받기</button>
    {record.error_message && <pre className="admin-ocr-warning admin-ocr-transcription">{record.error_message}</pre>}
    <h4>저장된 본문</h4><pre className="admin-ocr-transcription">{record.ocr_text ?? "없음"}</pre>
    <h4>별도 저장 수식</h4><pre className="admin-ocr-transcription">{record.equation_latex ?? "없음"}</pre>
    <h4>별도 저장 도형 설명</h4><pre className="admin-ocr-transcription">{record.figure_text ?? "없음"}</pre>
    {transcriptions.map((item, index) => <details key={index}><summary>모델이 읽은 전체 전사 · {item.label}</summary><pre className="admin-ocr-transcription">{item.text}</pre></details>)}
    <h4>모델 원문·표·도형·그래프·판독 불가·차이·추가 필드를 포함한 원본 JSON</h4>
    <p className="admin-ocr-help">저장된 JSON 문자열을 자르거나 항목을 걸러내지 않고 표시합니다. 저장 당시 누락된 모델 출력은 복원할 수 없습니다.</p>
    <pre className="admin-ocr-raw-json" tabIndex={0}>{record.raw_response_json ?? "저장된 원본 JSON이 없습니다."}</pre>
  </details>;
}
