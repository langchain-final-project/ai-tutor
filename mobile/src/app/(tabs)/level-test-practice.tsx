import { useLocalSearchParams } from 'expo-router';
import { View } from 'react-native';
import { useSession } from '../../auth/SessionProvider';
import { DiagnosticScreen } from '../../level-test/PracticeScreen';
export default function LevelTestPractice() {
  const { assessment, concept, type } = useLocalSearchParams<{ assessment?: string; concept?: string; type?: string }>();
  const owner = useSession().profile?.user_id;
  return <View style={{ flex: 1 }}><DiagnosticScreen key={`${owner}:${assessment}:${concept}:${type}`} assessment={assessment} concept={concept} typeCode={type} /></View>;
}
