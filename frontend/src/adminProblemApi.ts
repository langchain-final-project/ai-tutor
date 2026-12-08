import { ApiError, send } from "./auth";

export type Difficulty = "low" | "medium" | "high";
export type BankProblem = {
  problem_id: string; question_text: string; equation: string | null; answer: string | null;
  unit_id: string; grade: number; semester: number; unit_name: string;
  topic_code: string; topic_name: string; difficulty: Difficulty; question_type: string;
  review_status: "verified" | "source_imported";
};
export type ProblemDetail = BankProblem & {
  answer_text: string; figure_text: string | null; version: number; content_token: string; editable: boolean;
};
export type ProblemPage = { items: BankProblem[]; total: number; next_cursor: string | null };
export type BankOptions = {
  units: { unit_id: string; grade: number; semester: number; unit_name: string;
    topics: { topic_code: string; topic_name: string }[] }[];
  difficulties: { value: Difficulty; label: string }[];
};
export type BankSearch = { q: string; unit_id: string; topic_code: string; difficulty: string };
export const initialBankSearch: BankSearch = { q: "", unit_id: "", topic_code: "", difficulty: "" };
export type ProblemChanges = Partial<Pick<ProblemDetail,
  "question_text" | "equation" | "answer" | "answer_text" | "topic_code" | "difficulty">>;

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await send(path, options);
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, result?.detail);
  return result as T;
}

export const bankApi = {
  options: (signal: AbortSignal) => request<BankOptions>("/admin/problems/options", { signal }),
  list(search: BankSearch, cursor: string | null, signal: AbortSignal) {
    const query = new URLSearchParams();
    Object.entries(search).forEach(([key, value]) => { if (value.trim()) query.set(key, value.trim()); });
    if (cursor) query.set("cursor", cursor);
    return request<ProblemPage>(`/admin/problems?${query}`, { signal });
  },
  detail: (id: string, signal: AbortSignal) => request<ProblemDetail>(`/admin/problems/${encodeURIComponent(id)}`, { signal }),
  save(problem: ProblemDetail, changes: ProblemChanges) {
    return request<ProblemDetail>(`/admin/problems/${encodeURIComponent(problem.problem_id)}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ version: problem.version, content_token: problem.content_token, ...changes }),
    });
  },
};

export function bankError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 401) return "로그인 시간이 만료되었습니다. 다시 로그인해 주세요.";
    if (error.status === 403) return "관리자 권한이 필요합니다.";
    if (error.status === 404) return "문제를 찾을 수 없습니다. 목록을 새로고침해 주세요.";
    if (typeof error.detail === "string") return error.detail;
    if (error.status === 422) return "입력한 내용과 선택한 유형·난이도를 확인해 주세요.";
  }
  return "문제은행을 불러오거나 저장하지 못했어요. 연결 상태를 확인하고 다시 시도해 주세요.";
}
