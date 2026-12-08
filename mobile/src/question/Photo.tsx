import * as ImagePicker from 'expo-image-picker';
import { useEffect, useState } from 'react';
import { Image, Pressable, StyleSheet, Text, View } from 'react-native';
import { colors, fonts } from '../theme';
import type { PhotoAsset } from './api';
import { questionApi } from './useQuestionFlow';

export async function pickPhoto(camera = false): Promise<PhotoAsset | null> {
  if (camera) {
    const permission = await ImagePicker.requestCameraPermissionsAsync();
    if (!permission.granted) throw new Error('사진을 촬영하려면 카메라 권한이 필요해요. 사진 선택으로도 올릴 수 있어요.');
  }
  const options: ImagePicker.ImagePickerOptions = { mediaTypes: ['images'], allowsEditing: true, quality: 1, base64: false, exif: false };
  const result = camera ? await ImagePicker.launchCameraAsync(options) : await ImagePicker.launchImageLibraryAsync(options);
  if (result.canceled || !result.assets?.length) return null;
  const asset = result.assets[0];
  if ((asset.fileSize ?? 0) > 30 * 1024 * 1024) throw new Error('사진은 30MB 이하로 선택해 주세요.');
  return asset;
}
const blobData = (blob: Blob) => new Promise<string>((resolve, reject) => {
  const reader = new FileReader(); reader.onerror = () => reject(new Error('사진을 읽지 못했어요.'));
  reader.onload = () => typeof reader.result === 'string' ? resolve(reader.result) : reject(new Error('사진을 읽지 못했어요.'));
  reader.readAsDataURL(blob);
});
export function ProblemPhoto({ id, uri }: { id?: number; uri?: string }) {
  const [retry, setRetry] = useState(0);
  return <LoadedPhoto key={`${id ?? ''}:${uri ?? ''}:${retry}`} id={id} uri={uri} retry={() => setRetry(x => x + 1)} />;
}
function LoadedPhoto({ id, uri, retry }: { id?: number; uri?: string; retry(): void }) {
  const [source, setSource] = useState(uri || ''); const [ratio, setRatio] = useState(1.5);
  const [error, setError] = useState('');
  useEffect(() => {
    const c = new AbortController();
    if (!uri && id) questionApi.photo(id, c.signal).then(blobData).then(value => { if (!c.signal.aborted) setSource(value); })
      .catch(() => { if (!c.signal.aborted) setError('원본 사진을 불러오지 못했어요.'); });
    return () => c.abort();
  }, [id, uri]);
  return <View style={styles.frame}>{source ? <Image accessibilityLabel="선택한 문제 사진" source={{ uri: source }} resizeMode="contain" style={{ width: '100%', aspectRatio: ratio, minHeight: 120, maxHeight: 460 }}
    onLoad={e => { const { width, height } = e.nativeEvent.source; if (width && height) setRatio(width / height); }} onError={() => { setSource(''); setError('사진을 불러오지 못했어요.'); }} />
    : <Text style={styles.caption}>{error || '사진을 불러오고 있어요…'}</Text>}
    {error && <Pressable accessibilityRole="button" onPress={retry} style={styles.retry}><Text style={styles.caption}>다시 불러오기</Text></Pressable>}
  </View>;
}
const styles = StyleSheet.create({ frame: { backgroundColor: '#EFF3F9', padding: 12, borderRadius: 14, gap: 8 }, caption: { color: colors.muted, fontFamily: fonts.regular, fontSize: 12, lineHeight: 22 }, retry: { minHeight: 44, justifyContent: 'center' } });
