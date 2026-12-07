export type OcrBlockKind = "text" | "formula" | "table" | "figure" | "graph" | "unreadable" | "other";
export type OcrDocumentBlock = {
  id: string;
  kind: OcrBlockKind;
  label: string;
  text: string;
  rows: string[][];
  conditions: string[];
  formulas: string[];
  body_match?: string | null;
};
export type OcrCorrectionDocument = { schema_version: "ocr-document-v1"; body: string; blocks: OcrDocumentBlock[] };
export type OcrSource = {
  id: string; model_name: string; model_version: string | null; pipeline_version: string;
  status: "completed" | "failed"; ocr_text: string | null; equation_latex: string | null;
  figure_text: string | null; raw_response_json: string | null; error_message: string | null; created_at: string;
};
export type OcrCorrectionHistory = {
  revision: number; content_text: string; corrected_at: string; corrected_by: string | null;
  source_ocr_result_id: string | null; document: OcrCorrectionDocument | null;
};
