import type { ExpoConfig } from 'expo/config';

const config: ExpoConfig = {
  name: '딛고', slug: 'didgo-mobile', version: '1.0.3', scheme: 'didgo',
  orientation: 'default', userInterfaceStyle: 'light',
  icon: './assets/didgo-launcher.png',
  android: { allowBackup: false, blockedPermissions: ['android.permission.SYSTEM_ALERT_WINDOW'], versionCode: 4, adaptiveIcon: { foregroundImage: './assets/didgo-foreground.png', backgroundColor: '#12254C' }, package: 'com.didgo.student', predictiveBackGestureEnabled: true },
  ios: { bundleIdentifier: 'com.didgo.student', supportsTablet: false },
  plugins: ['expo-router', 'expo-font', 'expo-secure-store', './plugins/withLocalApi.cjs',
    ['expo-audio', { microphonePermission: '음성으로 질문할 때 마이크를 사용해요.', enableBackgroundRecording: false, enableBackgroundPlayback: false }],
    ['expo-camera', { cameraPermission: '문제와 풀이 사진을 촬영할 때 카메라를 사용해요.', microphonePermission: false, recordAudioAndroid: false }],
    ['expo-image-picker', { photosPermission: '문제와 풀이 사진을 선택할 때 사진을 사용해요.', cameraPermission: '문제와 풀이 사진을 촬영할 때 카메라를 사용해요.', microphonePermission: '음성으로 질문할 때 마이크를 사용해요.' }],
    ['expo-splash-screen', { backgroundColor: '#12254C', image: './assets/didgo-splash.png', imageWidth: 160 }]],
};
export default config;
