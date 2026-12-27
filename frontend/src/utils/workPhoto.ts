import type { Step } from "../api/solutionFlow"
import type { TutorWorkPhoto } from "../api/tutorSession"

export async function photoHash(file: File): Promise<string | undefined> {
  if (!globalThis.crypto?.subtle) return undefined
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer())
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("")
}

export function photoSteps(result: TutorWorkPhoto, localHash?: string): Step[] {
  const hash = result.image_sha256 ?? localHash
  if (!hash || !/^[0-9a-f]{64}$/.test(hash) || (localHash && localHash !== hash)) {
    throw new Error("요청한 사진과 결과가 일치하지 않아요.")
  }
  const steps = result.lines.map((line, index): Step => ({
    ...line, id: `photo-${hash.slice(0, 24)}-${index}`, source: "photo",
  })).filter(line => line.text.trim() || line.state === "uncertain")
  if (!steps.length) throw new Error("인식한 풀이를 읽을 수 없어요.")
  return steps
}
