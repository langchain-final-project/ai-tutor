import type { ExpoConfig } from 'expo/config';

const config: ExpoConfig = {
  name: '딛고', slug: 'didgo-mobile', version: '0.1.0', scheme: 'didgo',
  orientation: 'default', userInterfaceStyle: 'light',
  icon: './assets/icon.png',
  android: { package: 'com.didgo.student', predictiveBackGestureEnabled: true },
  ios: { bundleIdentifier: 'com.didgo.student', supportsTablet: false },
  plugins: ['expo-router', 'expo-font', 'expo-secure-store', './plugins/withLocalApi.cjs',
    ['expo-audio', { microphonePermission: '음성으로 질문할 때 마이크를 사용해요.', enableBackgroundRecording: false, enableBackgroundPlayback: false }],
    ['expo-camera', { cameraPermission: '문제와 풀이 사진을 촬영할 때 카메라를 사용해요.', microphonePermission: false, recordAudioAndroid: false }],
    ['expo-image-picker', { photosPermission: '문제와 풀이 사진을 선택할 때 사진을 사용해요.', cameraPermission: '문제와 풀이 사진을 촬영할 때 카메라를 사용해요.', microphonePermission: '음성으로 질문할 때 마이크를 사용해요.' }],
    ['expo-splash-screen', { backgroundColor: '#12254C', image: './assets/splash-icon.png', imageWidth: 160 }]],
};
export default config;
