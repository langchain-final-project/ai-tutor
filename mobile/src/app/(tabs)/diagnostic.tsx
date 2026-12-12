import { DiagnosticScreen } from '../../diagnostic/DiagnosticScreen';
import { useSession } from '../../auth/SessionProvider';
import { useLocalSearchParams } from 'expo-router';

export default function DiagnosticRoute() {
  const { profile } = useSession();
  const { assessment, concept, type } = useLocalSearchParams<{ assessment?: string; concept?: string; type?: string }>();
  return profile ? <DiagnosticScreen key={`${profile.user_id}:${assessment ?? ''}:${concept ?? ''}:${type ?? ''}`}
    assessment={assessment || undefined} concept={concept || undefined} typeCode={type || undefined} /> : null;
}
