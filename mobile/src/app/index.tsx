import { Redirect } from 'expo-router';
import { useSession } from '../auth/SessionProvider';
export default function Entry() { const { profile } = useSession(); return <Redirect href={profile ? '/(tabs)' : '/login'} />; }
