import { StyleSheet, Text, View } from 'react-native';
import { Icon, type IconName } from './Icon';
import { colors, fonts } from '../theme';
export function NextScreen({ title, text, icon }: { title: string; text: string; icon: IconName }) {
  return <View style={styles.next}><View style={styles.icon}><Icon name={icon} size={30} /></View><Text style={styles.title}>{title}</Text><Text style={styles.note}>{text}</Text></View>;
}
const styles = StyleSheet.create({ next: { flex: 1, backgroundColor: colors.white, padding: 24, gap: 16, alignItems: 'flex-start' }, icon: { backgroundColor: colors.lavender, padding: 16, borderRadius: 20 }, title: { fontFamily: fonts.bold, fontSize: 22, color: colors.navy }, note: { fontFamily: fonts.regular, fontSize: 13, lineHeight: 23, color: colors.muted } });
