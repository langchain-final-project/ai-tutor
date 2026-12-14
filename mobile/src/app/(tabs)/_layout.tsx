import { Redirect, Tabs } from 'expo-router';
import { Platform } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useSession } from '../../auth/SessionProvider';
import { AppHeader } from '../../components/AppHeader';
import { Icon, type IconName } from '../../components/Icon';
import { colors, fonts } from '../../theme';
// SDK 58 maps href:null to hidden:true, which removes the route from navigation.
// Auxiliary pages must remain routable; hide only their tab bar buttons.
const icons: Record<string, IconName> = { index: 'home', question: 'question', practice: 'book', learning: 'note', diagnostic: 'check' };
export default function TabLayout() {
  const { profile } = useSession();
  const { bottom } = useSafeAreaInsets();
  if (!profile) return <Redirect href="/login" />;
  // Some Android gesture bars overlay the app even when the reported inset is zero.
  // An explicit tab height includes its bottom padding in Expo Router.
  const bottomSpace = Math.max(20, bottom);
  const androidBar = Platform.OS === 'android'
    ? { height: 60 + bottomSpace, paddingTop: 4, paddingBottom: bottomSpace }
    : {};
  return <Tabs screenOptions={({ route }) => ({
    header: () => <AppHeader />,
    tabBarActiveTintColor: colors.navy, tabBarInactiveTintColor: '#73809A',
    tabBarStyle: { borderTopColor: colors.border, backgroundColor: colors.white, paddingTop: 8, ...androidBar },
    tabBarLabelStyle: { fontFamily: fonts.regular, fontSize: 10, paddingBottom: 3 },
    tabBarIcon: ({ focused }) => <Icon name={icons[route.name]} size={23} color={focused ? colors.navy : '#73809A'} />,
    sceneStyle: { backgroundColor: colors.white },
  })}>
    <Tabs.Screen name="index" options={{ title: '홈' }} />
    <Tabs.Screen name="question" options={{ title: '질문하기', headerShown: false }} />
    <Tabs.Screen name="practice" options={{ title: '단원 연습', headerShown: false }} />
    <Tabs.Screen name="diagnostic" options={{tabBarButton: () => null, tabBarItemStyle: {display:'none'}, title:'틀린 유형 연습하기',headerShown:false}} />
    <Tabs.Screen name="learning" options={{ title: '내 학습', headerShown: false }} />
    <Tabs.Screen name="level-test" options={{ tabBarButton: () => null, tabBarItemStyle: { display: 'none' }, tabBarStyle: { display: 'none' }, title: '레벨테스트', headerShown: false }} />
    <Tabs.Screen name="learning-record" options={{ tabBarButton: () => null, tabBarItemStyle: { display: 'none' }, title: '복습 노트', headerShown: false }} />
    <Tabs.Screen name="learning-growth" options={{ tabBarButton: () => null, tabBarItemStyle: { display: 'none' }, title: '성장 기록', headerShown: false }} />
    <Tabs.Screen name="settings" options={{tabBarButton: () => null, tabBarItemStyle: { display: 'none' },title:'설정',headerShown:false}} />
    <Tabs.Screen name="account-password" options={{tabBarButton: () => null, tabBarItemStyle: { display: 'none' },title:'비밀번호 변경',headerShown:false}} />
    <Tabs.Screen name="account-inquiry-detail" options={{tabBarButton: () => null, tabBarItemStyle: { display: 'none' },title:'내 문의',headerShown:false}} />
    <Tabs.Screen name="account-inquiry" options={{tabBarButton: () => null, tabBarItemStyle: { display: 'none' },title:'문의하기',headerShown:false}} />
    <Tabs.Screen name="today" options={{ tabBarButton: () => null, tabBarItemStyle: { display: 'none' }, title: '오늘 할 학습', headerShown: false }} />
    <Tabs.Screen name="continue" options={{ tabBarButton: () => null, tabBarItemStyle: { display: 'none' }, title: '이어서 풀기', headerShown: false }} />
  </Tabs>;
}
