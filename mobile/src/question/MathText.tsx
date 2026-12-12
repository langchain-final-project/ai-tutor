import { memo, useMemo, useState } from 'react';
import { Text, View } from 'react-native';
import { WebView } from 'react-native-webview';
import { colors, fonts } from '../theme';
import { mathHtml } from './math-html';
import { mathCss } from './math-assets';
export const MathText = memo(function MathText({ text }: { text: string }) {
  const [height, setHeight] = useState(42); const [failed, setFailed] = useState(false);
  const html = useMemo(() => mathHtml(text, mathCss), [text]);
  if (!text) return null;
  if (failed) return <Text selectable style={{ color: colors.text, fontFamily: fonts.regular, fontSize: 15, lineHeight: 27 }}>{text}</Text>;
  return <View accessibilityLabel={text} style={{ minHeight: height }}><WebView
    source={{ html, baseUrl: 'about:blank' }} style={{ height, backgroundColor: 'transparent' }}
    scrollEnabled={false} originWhitelist={['about:blank']} javaScriptEnabled
    allowFileAccess={false} allowFileAccessFromFileURLs={false} allowUniversalAccessFromFileURLs={false}
    setSupportMultipleWindows={false} mixedContentMode="never"
    onShouldStartLoadWithRequest={request => request.url === 'about:blank'}
    onMessage={event => { const value = Number(event.nativeEvent.data); if (Number.isFinite(value) && value > 0 && value <= 50000) setHeight(value); }}
    onError={() => setFailed(true)} onContentProcessDidTerminate={() => setFailed(true)}
  /></View>;
});
