import { readablePlainText } from '../question/math-html';
import { useRef, useState, type ComponentRef } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View, type NativeScrollEvent, type NativeSyntheticEvent } from 'react-native';
import { colors, fonts } from '../theme';
import type { StudyItem } from '../study/model';
import { Button, ui } from './components';
import type { Recommendation } from './model';

export type ActivitySlide = { id: 'next' | 'continue' | 'today'; label: string; recommendation: Recommendation };

type Props = {
  slides: ActivitySlide[];
  opening: boolean;
  error: string;
  open(item?: StudyItem): void;
  selectionChanged(): void;
};

export function LearningActivityCarousel({ slides, opening, error, open, selectionChanged }: Props) {
  // Choose once on entry. Refreshing records never advances the student's card.
  const [selected, setSelected] = useState(() => {
    const available = (id: ActivitySlide['id']) => slides.findIndex(slide => slide.id === id
      && slide.recommendation.item && !slide.recommendation.item.disabled);
    const ongoing = available('continue');
    const review = available('today');
    return ongoing >= 0 ? ongoing : review >= 0 ? review : 0;
  });
  const selectedRef = useRef(selected);
  const pager = useRef<ComponentRef<typeof ScrollView>>(null);
  const [width, setWidth] = useState(0);
  // Android cannot infer a horizontal pager's height inside a vertical ScrollView.
  const [height, setHeight] = useState(320);
  const [moving, setMoving] = useState(false);

  function remember(index: number) {
    if (index === selectedRef.current) return;
    selectedRef.current = index;
    setSelected(index);
    selectionChanged();
  }

  function select(index: number) {
    remember(index);
    // A tab click moves immediately; it never starts a timed rotation.
    pager.current?.scrollTo({ x: index * width, animated: false });
    setMoving(false);
  }

  function settled(event: NativeSyntheticEvent<NativeScrollEvent>) {
    if (!width) return;
    const index = Math.max(0, Math.min(slides.length - 1, Math.round(event.nativeEvent.contentOffset.x / width)));
    remember(index);
    setMoving(false);
  }

  return <View style={styles.section}>
    <View accessibilityRole="tablist" style={styles.tabs}>
      {slides.map((slide, index) => <Pressable key={slide.id} accessibilityRole="tab"
        accessibilityState={{ selected: selected === index }} onPress={() => select(index)}
        style={[styles.tab, selected === index && styles.selectedTab]}>
        <Text style={[styles.tabText, selected === index && styles.selectedTabText]}>{slide.label}</Text>
      </Pressable>)}
    </View>
    <View style={[styles.viewport, { height }]} onLayout={event => {
      const measured = event.nativeEvent.layout.width;
      if (measured > 0 && measured !== width) { setWidth(measured); setMoving(false); }
    }}>
      {width > 0 && <ScrollView key={width} ref={pager} horizontal pagingEnabled nestedScrollEnabled
        style={styles.pager} contentContainerStyle={styles.pagerContent}
        onContentSizeChange={(_width, measuredHeight) => {
          if (Number.isFinite(measuredHeight) && measuredHeight > 0) setHeight(Math.ceil(measuredHeight));
        }}
        showsHorizontalScrollIndicator={false} bounces={false}
        contentOffset={{ x: selected * width, y: 0 }}
        onScrollBeginDrag={() => setMoving(true)} onMomentumScrollBegin={() => setMoving(true)}
        onMomentumScrollEnd={settled} onScrollEndDrag={event => {
          if (Math.abs(event.nativeEvent.contentOffset.x / width - Math.round(event.nativeEvent.contentOffset.x / width)) < 0.001) settled(event);
        }}>
        {slides.map((slide, index) => {
          const value = slide.recommendation;
          const empty = slide.id !== 'next' && !value.item;
          const current = selected === index;
          return <View key={slide.id} style={[styles.slide, { width }]}
            pointerEvents={current && !moving ? 'auto' : 'none'}
            accessibilityElementsHidden={!current} importantForAccessibility={current ? 'auto' : 'no-hide-descendants'}>
            <View style={styles.card}>
              <Text style={ui.caption}>{slide.label}</Text>
              <Text accessibilityRole="header" style={styles.title}>{empty
                ? slide.id === 'today' ? '오늘 복습할 문제가 없어요' : '이어서 풀 문제가 없어요'
                : readablePlainText(value.title)}</Text>
              {empty ? <Text style={ui.body}>{value.next}</Text> : <>
                {[['현재', value.current], ['이번 목표', value.goal], ['다음 학습', value.next]].map(([label, text]) =>
                  <View key={label} style={styles.detailRow}><Text style={[ui.caption, styles.detailLabel]}>{label}</Text><Text style={styles.detailText}>{text}</Text></View>)}
                {!!value.reason && <Text style={ui.caption}>{readablePlainText(value.reason)}</Text>}
              </>}
              <View style={styles.action}>
                <Button text={opening ? '문제를 불러오고 있어요…' : empty ? '다음 학습 보기' : value.button}
                  disabled={opening || moving || (!empty && value.item?.disabled)}
                  onPress={() => {
                    if (!current || moving || opening) return;
                    if (empty) select(slides.findIndex(entry => entry.id === 'next'));
                    else open(value.item);
                  }} />
              </View>
              {!empty && value.item?.disabled && <Text style={ui.caption}>{readablePlainText(value.item.reason || '다음 학습을 확인하고 있어요.')}</Text>}
              {current && !!error && <Text accessibilityRole="alert" style={ui.error}>{error}</Text>}
            </View>
          </View>;
        })}
      </ScrollView>}
    </View>
    <View style={styles.pagination}>
      <View style={styles.dots}>{slides.map((slide, index) => <View key={slide.id} style={[styles.dot, selected === index && styles.activeDot]} />)}</View>
      <Text accessibilityLiveRegion="polite" style={ui.caption}>{selected + 1} / {slides.length} · 좌우로 넘겨보세요</Text>
    </View>
  </View>;
}

const styles = StyleSheet.create({
  section: { gap: 12 },
  tabs: { flexDirection: 'row', borderBottomWidth: 1, borderBottomColor: colors.border },
  tab: { flex: 1, minHeight: 48, justifyContent: 'center', alignItems: 'center', borderBottomWidth: 3, borderBottomColor: 'transparent', paddingHorizontal: 3 },
  selectedTab: { borderBottomColor: colors.navy },
  tabText: { fontFamily: fonts.medium, fontSize: 12, color: colors.muted },
  selectedTabText: { fontFamily: fonts.bold, color: colors.navy },
  viewport: { overflow: 'hidden', borderRadius: 20 },
  pager: { flexGrow: 0, height: '100%' },
  pagerContent: { alignItems: 'flex-start' },
  slide: { flexDirection: 'row' },
  card: { flex: 1, backgroundColor: '#DDE1F3', borderRadius: 20, padding: 20, gap: 14 },
  title: { fontFamily: fonts.bold, fontSize: 20, lineHeight: 31, color: colors.navy },
  detailRow: { flexDirection: 'row', gap: 14 },
  detailLabel: { width: 57 },
  detailText: { flex: 1, fontFamily: fonts.bold, fontSize: 12, lineHeight: 22, color: colors.navy },
  action: { alignSelf: 'flex-end', marginTop: 'auto', paddingTop: 12 },
  pagination: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 10 },
  dots: { flexDirection: 'row', alignItems: 'center', gap: 5 },
  dot: { width: 6, height: 6, borderRadius: 3, backgroundColor: colors.border },
  activeDot: { width: 18, backgroundColor: colors.navy },
});
