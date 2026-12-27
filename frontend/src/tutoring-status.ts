type StatusInput = {
  state: {session_end?: {reason:string} | null; solved?:boolean; visual_tutoring?:{status:string}|null};
  events: {intent:string;response:{verification?:{judgement:string;completion?:string}|null}}[];
  tutoring_status?: {status:'in_progress'|'completed';reason:'student'|'solved'|null};
};

export function tutoringStatus(session: StatusInput) {
  if (session.state.session_end?.reason === "student") return { status: "completed" as const, reason: "student" as const };
  if (session.tutoring_status) return session.tutoring_status;
  const verified = session.state.solved && session.events.some(event => event.intent === "submit" &&
    event.response.verification?.judgement === "correct" && event.response.verification.completion === "complete");
  const solved = verified || session.state.visual_tutoring?.status === "completed";
  return { status: solved ? "completed" as const : "in_progress" as const, reason: solved ? "solved" as const : null };
}
