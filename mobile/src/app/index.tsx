import { Redirect } from 'expo-router';
import { useSession } from '../auth/SessionProvider';
import { ActivityIndicator } from 'react-native';
import { useQuestionDraft } from '../question/QuestionProvider';
export default function Entry() {
  const { profile } = useSession();
  const { draft, hydrated } = useQuestionDraft();
  if (profile && !hydrated) return <ActivityIndicator accessibilityLabel="작성 중인 문제를 복구하고 있어요" />;
  return <Redirect href={!profile ? '/login' : draft.photoRecovered ? '/(tabs)/question' : '/(tabs)'} />;
}
