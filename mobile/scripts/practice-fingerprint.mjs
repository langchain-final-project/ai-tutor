import { createHash } from 'node:crypto';

export function practiceFingerprint(path, bytes) {
  // Text fingerprints stay stable across Git's Windows and Unix checkouts.
  const content = /\.(?:json|tsx?|css)$/i.test(path)
    ? bytes.toString('utf8').replaceAll('\r\n', '\n')
    : bytes;
  return createHash('sha256').update(content).digest('hex');
}
