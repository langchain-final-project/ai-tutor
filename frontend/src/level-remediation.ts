import type { LevelTestRemediation } from './level-test-api';

type Remediation = Pick<LevelTestRemediation, 'types' | 'concepts'>;

// A type may span multiple concepts. Keep its practice action available until
// all linked concepts have actually run out of questions.
export function remediationTargets({ types, concepts }: Remediation) {
  if (!types?.length) return concepts.map(concept => ({
    ...concept, type_code: undefined, relatedIds: [concept.concept_id],
  }));
  return types.map(type => {
    const related = concepts.filter(concept => concept.type_codes?.includes(type.code));
    const exhausted = type.unavailable ?? (related.length > 0 && related.every(concept => concept.status === 'unavailable'));
    return {
      concept_id: '', title: type.name, type_code: type.code, answered: type.answered,
      status: type.completed ? 'practiced' : exhausted ? 'unavailable' : 'needs_practice',
      relatedIds: related.map(concept => concept.concept_id),
    };
  });
}

export const levelJudgements = {
  correct: '정답', incorrect: '오답', unanswered: '미응답', pending: '채점 보류',
} as const;
export const pendingAnswerHelp = '자동으로 채점하지 못했어요. 정답과 풀이를 확인해 주세요.';
export const unsupportedPractice = '일부 유형은 아직 연습 문제가 없어요.';
export const exhaustedPractice = '학습 기록은 그대로 남아 있어요. 나중에 새 문제를 다시 확인해 주세요.';

export function practiceDifficulty(level?: number | null) {
  return level == null ? '같은 유형의 새 문제 · 난이도 등급 미확정' : `연습 수준 ${level}`;
}

// A refresh may show the last action from a different device or another type.
// Scope depletion to the selected target whenever the server identifies it.
export function practiceUnavailable(remediation: Remediation | null | undefined, blocked: string | null | undefined,
  conceptId?: string, typeCode?: string) {
  if (typeCode) {
    const target = remediation?.types?.find(type => type.code === typeCode);
    if (target?.unavailable !== undefined) return target.unavailable;
  }
  if (conceptId) {
    const concept = remediation?.concepts.find(value => value.concept_id === conceptId);
    if (concept) return concept.status === 'unavailable';
  }
  return !!blocked;
}
