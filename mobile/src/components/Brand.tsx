import { View, StyleSheet } from 'react-native';
import { SvgXml } from 'react-native-svg';
import { brandSvg } from '../brand';
export function Brand() { return <View accessibilityLabel="딛고" accessible style={styles.logo}><SvgXml xml={brandSvg} width={58} height={32} /></View>; }
const styles = StyleSheet.create({ logo: { width: 58, height: 32 } });
