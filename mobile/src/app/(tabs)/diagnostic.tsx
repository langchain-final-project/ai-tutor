import { DiagnosticScreen } from '../../diagnostic/DiagnosticScreen';
import { useSession } from '../../auth/SessionProvider';
import { useLocalSearchParams } from 'expo-router';

export default function DiagnosticRoute() {
  const { profile } = useSession();
  const { assessment, concept } = useLocalSearchParams<{ assessment?: string; concept?: string }>();
  return profile ? <DiagnosticScreen key={`${profile.user_id}:${assessment ?? ''}:${concept ?? ''}`}
    assessment={assessment || undefined} concept={concept || undefined} /> : null;
}
