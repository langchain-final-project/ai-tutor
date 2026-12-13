import { router } from 'expo-router';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import { Button, ui } from '../learning/components';
import { formatRecordDate } from '../learning/model';
import { colors, fonts } from '../theme';
import type { LevelOverview, LevelSummary } from './api';

export function openLevelRound(id?: string) {
  router.navigate({ pathname: '/(tabs)/level-test', params: { round: id ?? '', from: 'learning' } });
}

export function openLevelPractice(assessment: string, concept: string, type?: string) {
  router.navigate({ pathname: '/(tabs)/level-test-practice', params: { assessment, concept: type ? '' : concept, type: type ?? '' } });
}

export function LevelHistory({ data, error, loading, refresh }: { data?: LevelOverview; error?: string; loading: boolean; refresh(): void }) {
  return <>
    {!!error && <View style={ui.card}>
      <Text accessibilityRole="alert" style={ui.error}>{error}</Text><Button text="다시 불러오기" onPress={refresh} />
    </View>}
    {!data && !error && loading && <View style={ui.center}><ActivityIndicator color={colors.navy} /><Text style={ui.body}>테스트 기록을 불러오고 있어요…</Text></View>}
    {data?.active_round && <ResultCard round={data.active_round} />}
    {data && <View style={styles.listHeading}>
      <Text accessibilityRole="header" style={styles.listTitle}>지난 테스트</Text>
      <Text style={ui.caption}>완료한 테스트 {data.results.length}개</Text>
    </View>}
    {data?.results.map(round => <ResultCard key={round.id} round={round} />)}
    {data && !data.active_round && !data.results.length && <View style={ui.card}>
      <Text accessibilityRole="header" style={ui.h3}>테스트 결과가 아직 없어요</Text>
      <Text style={ui.body}>10문제를 제출하면 여기에서 해설과 개념을 다시 볼 수 있어요.</Text>
      <Button text="레벨테스트 시작하기" onPress={() => openLevelRound()} />
    </View>}
  </>;
}

function ResultCard({ round }: { round: LevelSummary }) {
  const submitted = round.state === 'submitted';
  const concepts = round.remediation?.concepts ?? [];
  return <Pressable accessibilityRole="button" accessibilityLabel={`${round.number}회차 ${submitted ? '결과 보기' : '이어 풀기'}`}
    style={({ pressed }) => [styles.card, !submitted && styles.activeCard, pressed && styles.pressedCard]}
    onPress={() => openLevelRound(round.id)}>
    <View style={styles.cardHeading}>
      {submitted ? <Text style={styles.scope}>{round.scope_label}</Text> : <Text style={styles.activeBadge}>진행 중인 테스트</Text>}
      <Text style={styles.date}>{formatRecordDate(round.submitted_at ?? round.created_at)}</Text>
    </View>
    <View style={styles.resultRow}>
      <Text style={styles.roundTitle}>{round.number}회차 테스트</Text>
      {submitted && round.score && <View accessibilityLabel={`${round.score.total}문제 중 ${round.score.correct}문제 정답`} style={styles.scoreRow}>
        <Text style={styles.score}>{round.score.correct}</Text><Text style={styles.scoreTotal}>/ {round.score.total} 정답</Text>
      </View>}
    </View>
    {!submitted && <Text style={ui.body}>{round.scope_label}</Text>}
    <View style={styles.footer}>
      <View style={styles.progress}>
        {!submitted ? <Text style={ui.caption}>{round.answered_count}/10문제 입력</Text>
          : !!concepts.length ? <Text style={ui.caption}>
            추천 연습 {round.remediation?.answered ?? 0}문제
            {' · '}연습을 완료한 개념 {concepts.filter(concept => concept.status === 'practiced').length}개
          </Text> : !round.score ? <Text style={ui.caption}>점수 확인 중</Text> : null}
      </View>
      {submitted ? <Text style={styles.resultLink}>결과 보기 ›</Text>
        : <View style={styles.resumeButton}><Text style={styles.resumeText}>이어서 풀기</Text></View>}
    </View>
  </Pressable>;
}

const styles = StyleSheet.create({
  listHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12, minHeight: 32 },
  listTitle: { fontFamily: fonts.bold, fontSize: 15, color: colors.navy },
  card: { backgroundColor: colors.white, borderWidth: 1, borderColor: colors.border, borderRadius: 18, padding: 18, gap: 14 },
  activeCard: { backgroundColor: colors.paleYellow, borderColor: '#EDDC94' },
  pressedCard: { opacity: 0.75 },
  cardHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 },
  scope: { flexShrink: 1, fontFamily: fonts.medium, fontSize: 12, lineHeight: 21, color: colors.navy },
  date: { fontFamily: fonts.regular, fontSize: 10, lineHeight: 18, color: colors.muted },
  activeBadge: { fontFamily: fonts.bold, fontSize: 11, lineHeight: 19, color: colors.navy },
  resultRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 },
  roundTitle: { fontFamily: fonts.bold, fontSize: 19, lineHeight: 30, color: colors.navy },
  scoreRow: { flexDirection: 'row', alignItems: 'baseline', gap: 4 },
  score: { fontFamily: fonts.bold, fontSize: 29, lineHeight: 39, color: colors.navy },
  scoreTotal: { fontFamily: fonts.regular, fontSize: 11, color: colors.muted },
  footer: { borderTopWidth: 1, borderTopColor: colors.border, paddingTop: 12, flexDirection: 'row', alignItems: 'center', gap: 10 },
  progress: { flex: 1, minWidth: 0 },
  resultLink: { fontFamily: fonts.bold, fontSize: 12, color: colors.navy },
  resumeButton: { backgroundColor: colors.yellow, borderRadius: 11, paddingHorizontal: 15, minHeight: 44, justifyContent: 'center' },
  resumeText: { fontFamily: fonts.bold, fontSize: 12, color: colors.navy },
});
