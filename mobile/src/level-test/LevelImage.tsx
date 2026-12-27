import { useEffect, useState } from 'react';
import { Image, StyleSheet, Text, View } from 'react-native';
import { Button, ui } from '../learning/components';
import { colors } from '../theme';
import { levelApi } from './api';

function dataUri(blob: Blob) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = reject;
    reader.onload = () => typeof reader.result === 'string' ? resolve(reader.result) : reject(new Error('Invalid image'));
    reader.readAsDataURL(blob);
  });
}

export function LevelImage({ path }: { path: string }) {
  const [uri, setUri] = useState('');
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [ratio, setRatio] = useState(1.5);
  useEffect(() => {
    const controller = new AbortController();
    levelApi.image(path, controller.signal).then(dataUri).then(value => { if (!controller.signal.aborted) setUri(value); })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [path, attempt]);
  return <View style={styles.frame}>
    {uri && !failed ? <Image accessibilityLabel="문제 그림" resizeMode="contain" source={{ uri }}
      style={{ width: '100%', aspectRatio: ratio, maxHeight: 440, minHeight: 80 }}
      onLoad={event => { const { width, height } = event.nativeEvent.source; if (width && height) setRatio(width / height); }}
      onError={() => setFailed(true)} /> : <Text style={ui.caption}>{failed ? '문제 그림을 불러오지 못했어요.' : '문제 그림을 불러오고 있어요…'}</Text>}
    {failed && <Button text="그림 다시 불러오기" plain onPress={() => { setUri(''); setFailed(false); setAttempt(value => value + 1); }} />}
  </View>;
}

const styles = StyleSheet.create({ frame: { borderRadius: 12, backgroundColor: colors.background, padding: 10, gap: 8 } });
