import { router } from 'expo-router';
import { HomeScreen } from '../../screens/HomeScreen';
export default function Home() {
  return <HomeScreen open={(screen) => {
    if (screen === '질문하기') router.navigate({ pathname: '/(tabs)/question', params: { fresh: '1', session: '', resume: '', origin: 'question' } });
    else if (screen === '이어서 풀기') router.navigate('/(tabs)/continue');
    else if (screen === '오늘 할 학습') router.navigate('/(tabs)/today');
    else if (screen === '레벨테스트') router.navigate({ pathname: '/(tabs)/level-test', params: { round: '', from: 'home' } });
    else if (screen === '단원 연습') router.navigate('/(tabs)/practice');
    else router.push({ pathname: '/coming-soon', params: { title: screen } });
  }} />;
}
