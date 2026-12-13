import { router } from 'expo-router';
import { ScrollView, View } from 'react-native';
import { AppHeader } from '../components/AppHeader';
import { ui } from '../learning/components';
import { LevelHistory } from './LevelHistory';
import { LevelPageHeading, levelStyles } from './presentation';
import { useLevelOverview } from './useLevelOverview';

export function LevelTestHistoryScreen() {
  const overview = useLevelOverview();
  return <View style={ui.page}>
    <AppHeader />
    <ScrollView contentContainerStyle={[ui.content, levelStyles.content]}>
      <LevelPageHeading title="테스트 결과 목록" back={() => router.navigate({ pathname: '/(tabs)/level-test', params: { round: '', from: '' } })} />
      <LevelHistory {...overview} />
    </ScrollView>
  </View>;
}
