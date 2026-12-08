import { Redirect, router, useLocalSearchParams } from 'expo-router';
import { useSession } from '../auth/SessionProvider';
import { LoginScreen } from '../screens/LoginScreen';
export default function Login() {
  const { profile, setProfile } = useSession();
  const { registered, notice } = useLocalSearchParams<{ registered?: string; notice?: string }>();
  if (profile) return <Redirect href="/(tabs)" />;
  return <LoginScreen notice={notice} registrationComplete={registered === '1'} onLogin={(value) => { setProfile(value); router.replace('/(tabs)'); }} />;
}
