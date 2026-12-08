import { useCallback, useState } from 'react';
import { AccessibilityInfo, Animated, AppState, Easing, StyleSheet, View } from 'react-native';
import Svg, { Defs, LinearGradient, Path, Rect, Stop } from 'react-native-svg';
import { useFocusEffect } from 'expo-router';

const handwriting = ["M180 146C185 140 188 139 190 145", "M190 145C191 149 194 149 197 145", "M197 145C200 141 202 143 204 146", "M204 146C207 149 209 143 212 145", "M212 145C215 148 219 142 222 145", "M222 145C225 147 229 143 232 145", "M232 145L235 144"];
const starts = [.19, .27, .35, .43, .51, .59, .64];

export function BookWriting() {
  const [sceneWidth, setSceneWidth] = useState(260);
  const scale = sceneWidth / 320;
  const [progress] = useState(() => new Animated.Value(.5));
  useFocusEffect(useCallback(() => {
    let alive = true;
    let reduceMotion = true;
    let active = AppState.currentState === 'active';
    const animation = Animated.loop(Animated.timing(progress, {
      toValue: 1, duration: 4800, easing: Easing.linear,
      useNativeDriver: true, isInteraction: false,
    }));
    const update = () => {
      animation.stop();
      animation.reset();
      progress.setValue(.5);
      if (alive && active && !reduceMotion) { progress.setValue(0); animation.start(); }
    };
    const motion = AccessibilityInfo.addEventListener('reduceMotionChanged', value => { reduceMotion = value; update(); });
    const app = AppState.addEventListener('change', state => { active = state === 'active'; update(); });
    void AccessibilityInfo.isReduceMotionEnabled().then(value => {
      if (alive) { reduceMotion = value; update(); }
    }).catch(() => { /* Keep the static illustration when the preference is unavailable. */ });
    return () => { alive = false; animation.stop(); motion.remove(); app.remove(); };
  }, [progress]));


  return <View pointerEvents="none" accessible={false} accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={styles.scene} onLayout={event => setSceneWidth(event.nativeEvent.layout.width)}>
    <BookArt />
    {handwriting.map((d, i) => <Animated.View key={d} style={[StyleSheet.absoluteFill, { opacity: progress.interpolate({ inputRange: [0, starts[i], starts[i] + .025, .86, .92, 1], outputRange: [0, 0, 1, 1, 0, 0] }) }]}>
      <Svg width="100%" height="100%" viewBox="0 0 320 200"><Path d={d} fill="none" stroke="#496581" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" /></Svg>
    </Animated.View>)}
    <Animated.View style={[styles.pencil, { opacity: progress.interpolate({inputRange:[0,.84,.90,.96,1],outputRange:[1,1,0,0,1]}), transform: [
      { translateX: progress.interpolate({inputRange:[0,.12,.22,.30,.38,.46,.54,.62,.66,.90,.96,1],outputRange:[0,0,10*scale,17*scale,24*scale,32*scale,42*scale,52*scale,55*scale,55*scale,0,0]}) },
      { translateY: progress.interpolate({inputRange:[0,.12,.22,.30,.38,.46,.54,.62,.66,.84,.90,.96,1],outputRange:[0,0,-scale,-scale,0,-scale,0,-scale,-2*scale,-2*scale,-9*scale,-9*scale,0]}) },
    ] }]}><PencilArt /></Animated.View>
    <View style={styles.scanBounds}>
      <Animated.View style={[styles.scan, {
        opacity: progress.interpolate({ inputRange: [0, .08, .12, .82, .88, 1], outputRange: [0, 0, 1, 1, 0, 0] }),
        transform: [{ translateY: progress.interpolate({ inputRange: [0, .08, .82, 1], outputRange: [0, 0, 118 * scale, 118 * scale] }) }],
      }]}><ScanArt /></Animated.View>
    </View>
  </View>;
}
function BookArt() { return <Svg width="100%" height="100%" viewBox="0 0 320 200">
    <Rect x="54" y="45" width="212" height="134" rx="8" fill="#DDE1F3" stroke="#263C60" strokeWidth="2.4" />
    <Path d="M72 36h76q12 0 12 13v127q-4-6-12-6H72q-9 0-9-9V45q0-9 9-9Z" fill="#FFFFFF" stroke="#263C60" strokeWidth="2.4" strokeLinejoin="round" />
    <Path d="M160 49q0-13 13-13h75q9 0 9 9v116q0 9-9 9h-75q-9 0-13 6Z" fill="#FFFFFF" stroke="#263C60" strokeWidth="2.4" strokeLinejoin="round" />
    <Path d="M80 66q10-11 13-3t10 0q4-3 10 1m8-1q11 3 22 0M81 83q9-6 12 0t10-1q5 6 11 1t13 0q6-2 15-1M81 117q9-8 14-2t12 1q5-4 11-1t25 0M81 135q9-3 17 0t21 0M178 65q8-7 12-1t13 0q5-4 13 1t22-1M179 83q9-5 14 0t13-1q7 5 13 0t20 0M179 117q9-4 15 0t14-1q7 3 14 0" fill="none" stroke="#8997AE" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    <Path d="M28 47V30q0-10 10-10h18M264 20h18q10 0 10 10v17M28 166v14q0 10 10 10h18M264 190h18q10 0 10-10v-14" fill="none" stroke="#263C60" strokeWidth="2.4" strokeLinecap="round" />
</Svg>; }
function PencilArt() { return <Svg width="100%" height="100%" viewBox="0 0 88 88">
    <Path d="m60 14 5-5q4-4 8 0l6 6q4 4 0 8l-5 5Z" fill="#FFE879" stroke="#263C60" strokeWidth="2.3" strokeLinejoin="round" />
    <Path d="m16 58 44-44 14 14-44 44Z" fill="#FEE160" stroke="#263C60" strokeWidth="2.3" strokeLinejoin="round" />
    <Path d="m23 65 44-44 6 6-44 44Z" fill="#F3CB45" />
    <Path d="m16 58 14 14-22 8Z" fill="#E2EAF3" stroke="#263C60" strokeWidth="2.3" strokeLinejoin="round" />
    <Path d="m8 80 4-11 7 7Z" fill="#263C60" />
    <Path d="m58 17 13 13" stroke="#FFFFFF" strokeWidth="2" />
</Svg>; }
function ScanArt() { return <Svg width="100%" height="100%" viewBox="0 0 264 56"><Defs><LinearGradient id="bookScan" x1="0" y1="0" x2="0" y2="1"><Stop offset="0" stopColor="#65C7DA" stopOpacity=".24" /><Stop offset="1" stopColor="#65C7DA" stopOpacity="0" /></LinearGradient></Defs><Rect x="0" y="1" width="264" height="55" fill="url(#bookScan)" /><Path d="M1 1h262" stroke="#62C3D8" strokeWidth="2.2" strokeLinecap="round" /></Svg>; }

const styles = StyleSheet.create({
  scene: { width: 232, maxWidth: '100%', aspectRatio: 320 / 200, alignSelf: 'center', marginVertical: 4 },
  pencil: { position: 'absolute', left: '53.75%', top: '33%', width: '27.5%', height: '44%' },
  // The red marks in the reference: top of the first writing row to the last row.
  scanBounds: { position: 'absolute', left: '8.75%', top: '21%', width: '82.5%', height: '59%', overflow: 'hidden' },
  scan: { position: 'absolute', top: 0, left: 0, width: '100%', aspectRatio: 264 / 56 },
});
