import type { LevelTestRemediation } from './level-test-api';

type Remediation = Pick<LevelTestRemediation, 'types' | 'concepts'>;

// 여러 개념에 걸친 유형은 연결된 모든 개념의 문항이 소진될 때까지 보충 연습 유지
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

// 다른 기기나 유형의 마지막 활동과 섞이지 않도록 선택한 대상의 소진 여부만 적용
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
