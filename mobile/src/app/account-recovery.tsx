import { Redirect } from 'expo-router';
import { useSession } from '../auth/SessionProvider';
import { RecoveryScreen } from '../screens/RecoveryScreen';
export default function AccountRecovery() {
  const { profile } = useSession();
  return profile ? <Redirect href="/(tabs)" /> : <RecoveryScreen />;
}
