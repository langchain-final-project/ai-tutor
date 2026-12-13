import { Pressable, StyleSheet, Text, View } from 'react-native';
import { colors, fonts } from '../theme';

export function LevelPageHeading({ title, back, history }: { title: string; back?(): void; history?(): void }) {
  return <View style={levelStyles.headingRow}>
    <View style={levelStyles.headingLeft}>
      {back && <Pressable accessibilityRole="button" accessibilityLabel="레벨 테스트 이전 화면" onPress={back} style={levelStyles.back}><Text style={levelStyles.backText}>‹</Text></Pressable>}
      <Text accessibilityRole="header" style={levelStyles.title}>{title}</Text>
    </View>
    {history && <Pressable accessibilityRole="button" onPress={history} style={levelStyles.historyButton}><Text style={levelStyles.historyText}>지난 결과 보기</Text></Pressable>}
  </View>;
}

export const levelStyles = StyleSheet.create({
  content: { width: '100%', maxWidth: 720, alignSelf: 'center', gap: 18, paddingBottom: 36 },
  headingRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, minHeight: 48 },
  headingLeft: { flexDirection: 'row', alignItems: 'center', flex: 1, gap: 6 },
  title: { fontFamily: fonts.bold, fontSize: 21, lineHeight: 32, color: colors.navy, flexShrink: 1 },
  back: { minWidth: 32, minHeight: 48, alignItems: 'center', justifyContent: 'center' },
  backText: { color: colors.navy, fontSize: 28 },
  historyButton: { backgroundColor: '#FFF5CB', borderWidth: 1, borderColor: colors.yellow, borderRadius: 11, minHeight: 44, paddingHorizontal: 12, justifyContent: 'center' },
  historyText: { fontFamily: fonts.bold, color: colors.navy, fontSize: 12 },
});
