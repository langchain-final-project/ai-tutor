import { memo, useMemo, useState } from 'react';
import { Text, View } from 'react-native';
import { WebView } from 'react-native-webview';
import { colors, fonts } from '../theme';
import { accessibleMathText, mathHtml, type MathSource } from './math-html';
import { mathCss } from './math-assets';
export const MathText = memo(function MathText({ text, onCellPress }: { text: MathSource; onCellPress?(row: number, column: number): void }) {
  const [height, setHeight] = useState(42); const [failed, setFailed] = useState(false);
  const editTables = !!onCellPress;
  const html = useMemo(() => mathHtml(text, mathCss, editTables), [text, editTables]);
  const spokenText = useMemo(() => accessibleMathText(text), [text]);
  if (!text.length) return null;
  if (failed) return <Text selectable style={{ color: colors.text, fontFamily: fonts.regular, fontSize: 15, lineHeight: 27 }}>{spokenText}</Text>;
  return <View accessibilityLabel={spokenText} style={{ minHeight: height }}><WebView
    source={{ html, baseUrl: 'about:blank' }} style={{ height, backgroundColor: 'transparent' }}
    scrollEnabled nestedScrollEnabled overScrollMode="never" originWhitelist={['about:blank']} javaScriptEnabled
    allowFileAccess={false} allowFileAccessFromFileURLs={false} allowUniversalAccessFromFileURLs={false}
    setSupportMultipleWindows={false} mixedContentMode="never"
    onShouldStartLoadWithRequest={request => request.url === 'about:blank'}
    onMessage={event => {
      const value = Number(event.nativeEvent.data);
      if (Number.isFinite(value) && value > 0 && value <= 50000) { setHeight(value); return; }
      try {
        const cell = JSON.parse(event.nativeEvent.data);
        if (cell.type === 'table-cell' && Number.isInteger(cell.row) && cell.row >= 0 && cell.row < 200 && Number.isInteger(cell.column) && cell.column >= 0 && cell.column < 40) onCellPress?.(cell.row,cell.column);
      } catch { /* Ignore messages outside the height and table-cell contract. */ }
    }}
    onError={() => setFailed(true)} onContentProcessDidTerminate={() => setFailed(true)}
  /></View>;
});
