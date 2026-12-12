import { router } from 'expo-router';
import { ActivityIndicator, Pressable, Text, View } from 'react-native';
import { Button, ui } from '../learning/components';
import { formatRecordDate } from '../learning/model';
import { colors } from '../theme';
import type { LevelOverview, LevelSummary } from './api';

export function openLevelRound(id?: string) {
  router.navigate({ pathname: '/(tabs)/level-test', params: { round: id ?? '', from: 'learning' } });
}

export function openLevelPractice(assessment: string, concept: string, type?: string) {
  router.navigate({ pathname: '/(tabs)/diagnostic', params: { assessment, concept: type ? '' : concept, type: type ?? '' } });
}

export function LevelHistory({ data, error, loading, refresh }: { data?: LevelOverview; error?: string; loading: boolean; refresh(): void }) {
  return <>
    {!!error && <View style={ui.card}>
      <Text accessibilityRole="alert" style={ui.error}>{error}</Text><Button text="다시 불러오기" onPress={refresh} />
    </View>}
    {!data && !error && loading && <View style={ui.center}><ActivityIndicator color={colors.navy} /><Text style={ui.body}>테스트 기록을 불러오고 있어요…</Text></View>}
    {data?.active_round && <ResultCard round={data.active_round} />}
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
    style={ui.card} onPress={() => openLevelRound(round.id)}>
    <View style={ui.row}>
      <Text style={ui.h3}>{round.number}회차</Text>
      <Text style={ui.caption}>{formatRecordDate(round.submitted_at ?? round.created_at)}</Text>
    </View>
    <Text style={ui.body}>{round.scope_label}</Text>
    {!!concepts.length && <Text style={ui.caption}>
      추천 연습 {round.remediation?.answered ?? 0}문제
      {' · '}연습을 완료한 개념 {concepts.filter(concept => concept.status === 'practiced').length}개
    </Text>}
    <View style={ui.row}>
      <Text style={ui.caption}>{submitted && round.score ? `정답 ${round.score.correct}/${round.score.total}` : `${round.answered_count}/10문제 입력`}</Text>
      <Text style={ui.link}>{submitted ? '결과 보기' : '이어서 풀기'} ›</Text>
    </View>
  </Pressable>;
}
