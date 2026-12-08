import { ActivityIndicator, Text, View } from 'react-native';
import { Stack } from 'expo-router';
import { SafeAreaProvider } from 'react-native-safe-area-context';
import { useFonts } from 'expo-font';
import { NotoSansKR_400Regular } from '@expo-google-fonts/noto-sans-kr/400Regular';
import { NotoSansKR_500Medium } from '@expo-google-fonts/noto-sans-kr/500Medium';
import { NotoSansKR_700Bold } from '@expo-google-fonts/noto-sans-kr/700Bold';
import { StatusBar } from 'expo-status-bar';
import { SessionProvider } from '../auth/SessionProvider';
import { QuestionProvider } from '../question/QuestionProvider';
import { colors } from '../theme';

export default function RootLayout() {
  const [loaded, error] = useFonts({ NotoSansKR_400Regular, NotoSansKR_500Medium, NotoSansKR_700Bold });
  return <SafeAreaProvider><StatusBar style="light" />{!loaded || error ? <View style={{ flex: 1, backgroundColor: colors.background, alignItems: 'center', justifyContent: 'center', padding: 24 }}>{error ? <Text>글꼴을 불러오지 못했어요. 앱을 다시 실행해 주세요.</Text> : <ActivityIndicator color={colors.navy} />}</View> : <SessionProvider><QuestionProvider>
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.white } }}>
      <Stack.Screen name="index" />
      <Stack.Screen name="login" />
      <Stack.Screen name="signup" />
      <Stack.Screen name="account-recovery" />
      <Stack.Screen name="(tabs)" />
      <Stack.Screen name="settings" />
      <Stack.Screen name="coming-soon" options={{ presentation: 'modal' }} />
    </Stack>
  </QuestionProvider></SessionProvider>}</SafeAreaProvider>;
}
