import { Pressable, Text } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { Redirect, router, useLocalSearchParams } from 'expo-router';
import { useSession } from '../auth/SessionProvider';
import { NextScreen } from '../components/NextScreen';
import { colors, fonts } from '../theme';
export default function ComingSoon() {
  const { profile } = useSession(); const { title } = useLocalSearchParams<{ title: string }>();
  if (!profile) return <Redirect href="/login" />;
  return <SafeAreaView style={{ flex: 1, backgroundColor: colors.white }}><Pressable accessibilityRole="button" onPress={() => router.back()} style={{ minHeight: 48, paddingHorizontal: 24, justifyContent: 'center' }}><Text style={{ fontFamily: fonts.bold, color: colors.navy }}>← 홈으로</Text></Pressable><NextScreen title={title ?? ''} text="아직 앱에 연결되지 않은 화면이에요. 사용 가능한 학습 기능은 하단 탭에서 이용해 주세요." icon="calendar" /></SafeAreaView>;
}
