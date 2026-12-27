import { createHash } from 'node:crypto';

// 운영체제별 줄바꿈 차이를 없애 빌드 입력과 해시 계산에 같은 텍스트 사용
export function normalizeSourceText(bytes) {
  return bytes.toString('utf8').replaceAll('\r\n', '\n');
}

export function practiceFingerprint(path, bytes) {
  const content = /\.(?:json|tsx?|css)$/i.test(path)
    ? normalizeSourceText(bytes)
    : bytes;
  return createHash('sha256').update(content).digest('hex');
}
