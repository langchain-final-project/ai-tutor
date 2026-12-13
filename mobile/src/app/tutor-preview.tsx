import { Redirect } from 'expo-router';
import { QuestionScreenContent } from '../screens/QuestionScreen';
import { useTutorPreview } from '../question/useTutorPreview';

function Preview() {
  return <QuestionScreenContent flow={useTutorPreview()} preview />;
}

export default function TutorPreview() {
  return __DEV__ ? <Preview /> : <Redirect href="/" />;
}
