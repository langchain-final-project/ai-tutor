import { Pressable, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { Brand } from './Brand';
import { Icon } from './Icon';
import { colors } from '../theme';
export function AppHeader() {
  const insets = useSafeAreaInsets();
  return <View style={[styles.header, { paddingTop: insets.top, height: insets.top + 70 }]}><Brand /><Pressable accessibilityRole="button" accessibilityLabel="설정 열기" onPress={() => router.push('/(tabs)/settings')} style={styles.settings}><Icon name="settings" size={24} color={colors.white} /></Pressable></View>;
}
const styles = StyleSheet.create({ header: { backgroundColor: colors.navy, paddingHorizontal: 22, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' }, settings: { minWidth: 44, minHeight: 44, alignItems: 'center', justifyContent: 'center' } });
