import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { colors, fonts } from '../theme';
export function StudyHeader({ title, back }: { title: string; back(): void }) {
  const safe = useSafeAreaInsets();
  return <View style={[styles.header, { paddingTop: safe.top, height: safe.top + 62 }]}><Pressable accessibilityRole="button" accessibilityLabel="뒤로" onPress={back} style={styles.back}><Text style={styles.arrow}>←</Text></Pressable><Text style={styles.title}>{title}</Text></View>;
}
const styles = StyleSheet.create({ header: { backgroundColor: colors.navy, flexDirection: 'row', alignItems: 'center', paddingHorizontal: 12 }, back: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' }, arrow: { color: colors.white, fontSize: 24 }, title: { fontFamily: fonts.bold, color: colors.white, fontSize: 14 } });
