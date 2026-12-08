import * as SecureStore from 'expo-secure-store';
import { createApi } from './client';

export const apiOrigin = (process.env.EXPO_PUBLIC_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');
const url = new URL(apiOrigin);
if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash || url.pathname !== '/') {
  throw new Error('EXPO_PUBLIC_API_URL에는 서버 원점 주소만 입력해 주세요.');
}
if (!__DEV__ && url.protocol !== 'https:') throw new Error('배포 앱은 HTTPS API 주소가 필요합니다.');
const key = `didgo.session.${apiOrigin.replace(/[^a-zA-Z0-9._-]/g, '_')}`;
export const api = createApi(apiOrigin, {
  read: () => SecureStore.getItemAsync(key),
  save: (value) => SecureStore.setItemAsync(key, value, { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY }),
  clear: () => SecureStore.deleteItemAsync(key),
});
