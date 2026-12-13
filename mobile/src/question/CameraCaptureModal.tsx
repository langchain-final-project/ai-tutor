import { CameraView, useCameraPermissions } from 'expo-camera';
import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, AppState, Modal, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { colors, fonts } from '../theme';
import { questionMessage, type PhotoAsset } from './api';
import { pictureSizeForOcr } from './camera';
import { PhotoCropView } from './PhotoCropView';
import { cropPhoto } from './crop-photo';
import { wholePhoto } from './photo-crop';

type Props = { close(): void; select(photo: PhotoAsset): Promise<void>; purpose?: 'problem' | 'work' };

export function CameraCaptureModal({ close, select, purpose = 'problem' }: Props) {
  const [permission, requestPermission] = useCameraPermissions();
  const [active, setActive] = useState(AppState.currentState !== 'background');
  const [ready, setReady] = useState(false);
  const [pictureSize, setPictureSize] = useState<string>();
  const [photo, setPhoto] = useState<PhotoAsset | null>(null);
  const [crop, setCrop] = useState(wholePhoto);
  const [busy, setBusy] = useState<'capture' | 'save' | ''>('');
  const [error, setError] = useState('');
  const camera = useRef<CameraView | null>(null);
  const alive = useRef(true), generation = useRef(0), locked = useRef(false);
  const insets = useSafeAreaInsets();
  useEffect(() => {
    alive.current = true;
    generation.current++;
    const subscription = AppState.addEventListener('change', value => {
      if (value !== 'active') { generation.current++; setReady(false); }
      setActive(value === 'active');
    });
    return () => { alive.current = false; subscription.remove(); };
  }, []);
  function cancel() { if (busy === 'save') return; generation.current++; close(); }
  async function cameraReady() {
    const version = generation.current;
    if (!pictureSize) {
      try {
        const sizes = await camera.current?.getAvailablePictureSizesAsync();
        if (alive.current && version === generation.current && sizes) setPictureSize(pictureSizeForOcr(sizes));
      } catch { /* The native camera can choose its supported default if enumeration fails. */ }
    }
    if (alive.current && version === generation.current) setReady(true);
  }
  async function capture() {
    if (locked.current || !ready || !active || !camera.current) return;
    locked.current = true; setBusy('capture'); setError('');
    const version = generation.current;
    try {
      const captured = await camera.current.takePictureAsync({ quality: 1, base64: false, exif: false, skipProcessing: false });
      if (!alive.current || version !== generation.current) return;
      if (!captured?.uri || !captured.width || !captured.height) throw new Error('No captured photo');
      setPhoto({ uri: captured.uri, width: captured.width, height: captured.height, mimeType: 'image/jpeg', fileName: `photo-${Date.now()}.jpg` });
      setCrop(wholePhoto);
      setReady(false);
    } catch {
      if (alive.current && version === generation.current) setError('사진을 촬영하지 못했어요. 다시 촬영해 주세요.');
    } finally {
      locked.current = false;
      if (alive.current) setBusy('');
    }
  }
  async function accept() {
    if (!photo || locked.current) return;
    locked.current = true; setBusy('save'); setError('');
    try {
      const selected = await cropPhoto(photo, crop);
      if (!alive.current) return;
      await select(selected);
      if (alive.current) close();
    }
    catch (failure) { if (alive.current) setError(questionMessage(failure)); }
    finally { locked.current = false; if (alive.current) setBusy(''); }
  }
  return <Modal hardwareAccelerated animationType="slide" presentationStyle="fullScreen" onRequestClose={cancel} supportedOrientations={['portrait', 'landscape']}>
    <View style={[styles.page, { paddingTop: insets.top, paddingBottom: insets.bottom }]}>
      <View style={styles.header}><Text style={styles.title}>{photo ? purpose === 'work' ? '풀이 범위 선택' : '문제 범위 선택' : purpose === 'work' ? '풀이 촬영' : '문제 촬영'}</Text><Pressable accessibilityRole="button" accessibilityLabel="촬영 닫기" disabled={busy === 'save'} onPress={cancel} style={styles.button}><Text style={styles.label}>닫기</Text></Pressable></View>
      <Text style={styles.caption}>{photo ? '노란 네 모서리를 끌어 읽을 범위를 맞춰 주세요. 선택 영역 안을 끌면 이동할 수 있어요.' : purpose === 'work' ? '직접 쓴 풀이가 화면에 들어오도록 맞춰 주세요.' : '풀 문제 한 개와 도형이 화면에 들어오도록 맞춰 주세요.'}</Text>
      <View style={styles.preview}>
        {photo ? <PhotoCropView photo={photo} crop={crop} disabled={!!busy} change={setCrop} />
          : !permission ? <ActivityIndicator color={colors.yellow} />
          : !permission.granted ? <View style={styles.permission}><Text style={styles.caption}>사진 촬영을 위해 카메라 권한을 허용해 주세요.{permission.canAskAgain === false ? '\n태블릿 설정에서 딛고의 카메라 권한을 허용해 주세요.' : ''}</Text><Pressable accessibilityRole="button" disabled={permission.canAskAgain === false} onPress={() => { void requestPermission().catch(() => setError('카메라 권한을 확인하지 못했어요. 다시 시도해 주세요.')); }} style={styles.button}><Text style={styles.label}>카메라 권한 허용</Text></Pressable></View>
          : active ? <CameraView ref={camera} style={styles.image} facing="back" mode="picture" pictureSize={pictureSize} onCameraReady={() => { void cameraReady(); }} onMountError={() => { setReady(false); setError('카메라를 시작하지 못했어요. 닫았다가 다시 열어 주세요.'); }} />
          : <Text style={styles.caption}>카메라를 다시 준비하고 있어요.</Text>}
      </View>
      {!!error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
      {!!busy && <ActivityIndicator color={colors.yellow} />}
      <View style={styles.actions}>{photo ? <>
        <Pressable accessibilityRole="button" disabled={!!busy} onPress={() => { generation.current++; setPhoto(null); setReady(false); setError(''); }} style={styles.button}><Text style={styles.label}>다시 촬영</Text></Pressable>
        <Pressable accessibilityRole="button" disabled={!!busy} onPress={() => setCrop(wholePhoto)} style={styles.button}><Text style={styles.label}>전체 선택</Text></Pressable>
        <Pressable accessibilityRole="button" disabled={!!busy} onPress={() => { void accept(); }} style={[styles.button, styles.primary]}><Text style={styles.primaryLabel}>이 범위 사용</Text></Pressable>
      </> : <Pressable accessibilityRole="button" disabled={!ready || !!busy || !active} onPress={() => { void capture(); }} style={[styles.button, styles.primary, (!ready || !!busy) && styles.disabled]}><Text style={styles.primaryLabel}>촬영하기</Text></Pressable>}</View>
    </View>
  </Modal>;
}

const styles = StyleSheet.create({
  page: { flex: 1, backgroundColor: '#101725', gap: 14 }, header: { paddingHorizontal: 18, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  title: { color: colors.white, fontFamily: fonts.bold, fontSize: 19 }, caption: { color: colors.white, fontFamily: fonts.regular, fontSize: 14, lineHeight: 23, paddingHorizontal: 18 },
  preview: { flex: 1, alignItems: 'center', justifyContent: 'center', overflow: 'hidden' }, image: { width: '100%', height: '100%' }, permission: { gap: 20 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', gap: 8, paddingHorizontal: 12, paddingBottom: 18 }, button: { minHeight: 48, minWidth: 80, paddingHorizontal: 16, paddingVertical: 13, borderRadius: 14, alignItems: 'center', justifyContent: 'center' },
  primary: { backgroundColor: colors.yellow }, primaryLabel: { color: colors.navy, fontFamily: fonts.bold, fontSize: 16 }, label: { color: colors.white, fontFamily: fonts.bold, fontSize: 15 }, disabled: { opacity: 0.5 },
  error: { color: '#FFD2D2', fontFamily: fonts.regular, fontSize: 13, lineHeight: 22, paddingHorizontal: 18 },
});
