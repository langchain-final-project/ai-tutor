import { Pressable, StyleSheet, Text, View } from 'react-native';
import { Icon } from '../components/Icon';
import { colors, fonts } from '../theme';
import { MathText } from './MathText';
import type { Step, StepFeedback } from './types';

const yellow = { borderColor: '#D97706', backgroundColor: '#FFFBEB', text: '#92400E' };
const tones = {
  correct: { borderColor: '#15803D', backgroundColor: '#F0FDF4', text: '#166534' },
  first_error: { borderColor: '#B91C1C', backgroundColor: '#FEF2F2', text: '#991B1B' },
  review: yellow,
  uncertain: yellow,
  unreviewed: { borderColor: '#CBD5E1', backgroundColor: '#F8FAFC', text: '#475569' },
} satisfies Record<StepFeedback['status'], typeof yellow>;

type Props = {
  step: Step;
  position: number;
  feedback?: Pick<StepFeedback, 'status' | 'label'>;
  locked: boolean;
  onDelete(): void;
};

export function WorkLine({ step, position, feedback, locked, onDelete }: Props) {
  const tone = tones[feedback?.status ?? 'unreviewed'] ?? tones.unreviewed;
  const label = feedback?.label ?? (step.state === 'uncertain' ? '읽기 확인 필요' : '');
  return (
    <View style={[styles.line, { borderColor: tone.borderColor, backgroundColor: tone.backgroundColor }]}>
      <View style={styles.content}>
        <Text style={[styles.caption, { color: tone.text }]}>{position}번 줄{label && ` · ${label}`}</Text>
        <MathText text={step.text} />
      </View>
      <Pressable accessibilityRole="button" accessibilityLabel={`${position}번째 풀이 지우기`}
        disabled={locked} onPress={onDelete} hitSlop={8} style={styles.remove}>
        <Icon name="minus" size={18} color={colors.muted} />
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  line: { flexDirection: 'row', gap: 8, alignItems: 'center', borderWidth: 1, borderLeftWidth: 4, padding: 10, borderRadius: 14 },
  content: { flex: 1, gap: 4 },
  caption: { fontFamily: fonts.bold, fontSize: 12, lineHeight: 20 },
  remove: { backgroundColor: colors.white, borderColor: colors.border, borderWidth: 1, width: 30, height: 30,
    borderRadius: 15, justifyContent: 'center', alignItems: 'center' },
});
