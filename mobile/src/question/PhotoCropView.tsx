import { useRef, useState } from 'react';
import { Image, StyleSheet, View } from 'react-native';
import { colors } from '../theme';
import type { PhotoAsset } from './api';
import { dragPhotoCrop, photoCropHandle, type CropHandle, type PhotoCrop } from './photo-crop';

type Props = { photo: PhotoAsset; crop: PhotoCrop; disabled: boolean; change(crop: PhotoCrop): void };
export function PhotoCropView({ photo, crop, disabled, change }: Props) {
  const [size, setSize] = useState({ width: 0, height: 0 });
  const scale = Math.max(0, Math.min((size.width - 48) / photo.width, (size.height - 48) / photo.height));
  const width = photo.width * scale, height = photo.height * scale;
  const frame = { x: (size.width - width) / 2, y: (size.height - height) / 2, width, height };
  const gesture = useRef<{ crop: PhotoCrop; handle: CropHandle; frame: typeof frame; pageX: number; pageY: number } | null>(null);
  const left = crop.x * width, top = crop.y * height, selectedWidth = crop.width * width, selectedHeight = crop.height * height;
  return <View testID="photo-crop" accessibilityLabel="사진 범위 조절" style={styles.stage}
    onLayout={event => { const { width, height } = event.nativeEvent.layout; setSize(previous => previous.width === width && previous.height === height ? previous : { width, height }); }}
    onStartShouldSetResponder={() => !disabled && width > 0}
    onResponderGrant={event => {
      const { locationX, locationY, pageX, pageY } = event.nativeEvent;
      const handle = photoCropHandle(crop, (locationX - frame.x) / width, (locationY - frame.y) / height, 28 / width, 28 / height);
      gesture.current = handle ? { crop, handle, frame, pageX, pageY } : null;
    }}
    onResponderMove={event => {
      const start = gesture.current;
      if (!start || disabled || event.nativeEvent.touches.length !== 1 || start.frame.width !== width || start.frame.height !== height) return;
      change(dragPhotoCrop(start.crop, start.handle, (event.nativeEvent.pageX - start.pageX) / width, (event.nativeEvent.pageY - start.pageY) / height,
        { width: Math.min(start.crop.width, 44 / width), height: Math.min(start.crop.height, 44 / height) }));
    }}
    onResponderRelease={() => { gesture.current = null; }}
    onResponderTerminate={() => { gesture.current = null; }}>
    {width > 0 && <View pointerEvents="none" style={{ position: 'absolute', left: frame.x, top: frame.y, width, height }}>
      <Image accessibilityLabel="촬영한 사진 미리보기" source={{ uri: photo.uri }} resizeMode="contain" style={StyleSheet.absoluteFill} />
      <View style={[styles.shade, { left: 0, top: 0, width, height: top }]} />
      <View style={[styles.shade, { left: 0, top: top + selectedHeight, width, height: Math.max(0, height - top - selectedHeight) }]} />
      <View style={[styles.shade, { left: 0, top, width: left, height: selectedHeight }]} />
      <View style={[styles.shade, { left: left + selectedWidth, top, width: Math.max(0, width - left - selectedWidth), height: selectedHeight }]} />
      <View style={[styles.selection, { left, top, width: selectedWidth, height: selectedHeight }]} />
      {[[left, top], [left + selectedWidth, top], [left, top + selectedHeight], [left + selectedWidth, top + selectedHeight]].map(([x, y], i) =>
        <View key={i} style={[styles.handle, { left: x - 10, top: y - 10 }]} />)}
    </View>}
  </View>;
}
const styles = StyleSheet.create({
  stage: { width: '100%', height: '100%' }, shade: { position: 'absolute', backgroundColor: '#00000099' },
  selection: { position: 'absolute', borderWidth: 2, borderColor: colors.yellow },
  handle: { position: 'absolute', width: 20, height: 20, borderRadius: 10, backgroundColor: colors.yellow, borderWidth: 2, borderColor: colors.white },
});
