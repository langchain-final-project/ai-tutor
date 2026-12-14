import { lineMark } from '../../../frontend/src/tutor-session-copy.ts';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { Icon } from '../components/Icon';
import { colors, fonts } from '../theme';
import { MathText } from './MathText';
import type { Step, StepFeedback } from './types';

const yellow = { borderColor: '#D97706', backgroundColor: '#FFFBEB', text: '#92400E' };
const tones = {
  correct: { borderColor: '#15803D', backgroundColor: '#F0FDF4', text: '#166534' },
  ai_correct: { borderColor: '#0F766E', backgroundColor: '#F0FDFA', text: '#115E59' },
  ai_incorrect: { borderColor: '#C2410C', backgroundColor: '#FFF7ED', text: '#9A3412' },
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
  const [label, mark] = lineMark(step.state === 'uncertain' ? 'uncertain' : feedback?.status);
  return (
    <View style={[styles.line, { borderColor: tone.borderColor, backgroundColor: tone.backgroundColor }]}>
      <Text style={[styles.caption, { color: tone.text }]}>{position}번 줄</Text>
      <View style={styles.content}><MathText text={step.text} /></View>
      <Pressable accessibilityRole="button" accessibilityLabel={`${position}번째 풀이 지우기`}
        disabled={locked} onPress={onDelete} hitSlop={8} style={styles.remove}>
        <Icon name="minus" size={18} color={colors.muted} />
      </Pressable>
      {feedback && <Text accessibilityLabel={label}
        style={[styles.mark, { color: tone.text }]}>{mark}</Text>}
    </View>
  );
}

const styles = StyleSheet.create({
  line: { flexDirection: 'row', gap: 8, alignItems: 'center', borderWidth: 1, borderLeftWidth: 4, paddingHorizontal: 10, paddingVertical: 5, borderRadius: 14 },
  content: { flex: 1, minWidth: 0 },
  caption: { fontFamily: fonts.bold, fontSize: 12, lineHeight: 20 },
  mark: { fontFamily: fonts.bold, fontSize: 21, width: 25, textAlign: 'center' },
  remove: { backgroundColor: colors.white, borderColor: colors.border, borderWidth: 1, width: 30, height: 30,
    borderRadius: 15, justifyContent: 'center', alignItems: 'center' },
});
