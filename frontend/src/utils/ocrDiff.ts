export type DiffPart = { kind: "same" | "removed" | "added"; text: string };

// Bound computation for unusually large transcriptions. The fallback still
// preserves both texts exactly, highlighting the unmatched middle as a block.
const MAX_DIFF_CELLS = 2_000_000;

export function diffOcrText(original: string, student: string): DiffPart[] {
  const a = original.match(/\s+|\\[a-zA-Z]+|[\p{L}\p{N}]+|[^\s]/gu) ?? [];
  const b = student.match(/\s+|\\[a-zA-Z]+|[\p{L}\p{N}]+|[^\s]/gu) ?? [];
  let prefix = 0;
  while (prefix < a.length && prefix < b.length && a[prefix] === b[prefix]) prefix++;
  let endA = a.length, endB = b.length;
  while (endA > prefix && endB > prefix && a[endA - 1] === b[endB - 1]) { endA--; endB--; }
  const parts: DiffPart[] = [];
  const append = (kind: DiffPart["kind"], text: string) => {
    if (!text) return;
    const previous = parts.at(-1);
    if (previous?.kind === kind) previous.text += text;
    else parts.push({ kind, text });
  };
  append("same", a.slice(0, prefix).join(""));
  const n = endA - prefix, m = endB - prefix;
  if ((n + 1) * (m + 1) > MAX_DIFF_CELLS) {
    append("removed", a.slice(prefix, endA).join(""));
    append("added", b.slice(prefix, endB).join(""));
  } else {
    const width = m + 1;
    const table = new Uint32Array((n + 1) * width);
    for (let i = n - 1; i >= 0; i--) {
      for (let j = m - 1; j >= 0; j--) {
        table[i * width + j] = a[prefix + i] === b[prefix + j]
          ? table[(i + 1) * width + j + 1] + 1
          : Math.max(table[(i + 1) * width + j], table[i * width + j + 1]);
      }
    }
    let i = 0, j = 0;
    while (i < n || j < m) {
      if (i < n && j < m && a[prefix + i] === b[prefix + j]) {
        append("same", a[prefix + i]); i++; j++;
      } else if (i < n && (j === m || table[(i + 1) * width + j] >= table[i * width + j + 1])) {
        append("removed", a[prefix + i++]);
      } else {
        append("added", b[prefix + j++]);
      }
    }
  }
  append("same", a.slice(endA).join(""));
  return parts;
}
