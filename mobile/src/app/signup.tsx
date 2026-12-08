import { Redirect, router } from 'expo-router';
import { useSession } from '../auth/SessionProvider';
import { SignupScreen } from '../screens/SignupScreen';

export default function Signup() {
  const { profile } = useSession();
  if (profile) return <Redirect href="/(tabs)" />;
  return <SignupScreen onBack={() => router.dismissTo('/login')}
    onComplete={() => router.dismissTo({ pathname: '/login', params: { registered: '1' } })} />;
}
