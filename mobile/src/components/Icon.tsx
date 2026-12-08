import Svg, { Circle, Path, Rect } from 'react-native-svg';
import { colors } from '../theme';
export type IconName = 'home' | 'question' | 'book' | 'note' | 'settings' | 'arrow' | 'calendar' | 'check' | 'image-plus' | 'plus' | 'minus';
export function Icon({ name, size = 24, color = colors.navy }: { name: IconName; size?: number; color?: string }) {
  return <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round">
    {name === 'home' && <><Path d="M3 10 12 3l9 7v10H3Z" /><Path d="M9 20v-7h6v7" /></>}
    {name === 'question' && <><Circle cx="12" cy="11" r="8" /><Path d="m8 18-2 4 5-3M9.7 8a2.5 2.5 0 0 1 4.7 1c0 1.7-2.4 1.8-2.4 3.5M12 16h.01" /></>}
    {name === 'book' && <><Path d="M12 5C8 2 3 4 3 4v15s5-2 9 1c4-3 9-1 9-1V4s-5-2-9 1ZM12 5v15" /></>}
    {name === 'note' && <><Path d="M15 4H6v17h12V10M3 7h5M3 11h5M3 15h5" /><Path d="m12 12 2.7-.7L22 4l-2-2-7.3 7.3Z" /></>}
    {name === 'settings' && <><Path d="m9 3-.5 2-2 .9-2-.6-2 3.4L4 10v3l-1.5 1.3 2 3.4 2-.6 2 .9.5 2h4l.5-2 2-.9 2 .6 2-3.4L20 13v-3l1.5-1.3-2-3.4-2 .6-2-.9-.5-2Z" /><Circle cx="12" cy="11.5" r="3" /></>}
    {name === 'plus' && <Path d="M5 12h14M12 5v14" />}
    {name === 'minus' && <Path d="M5 12h14" />}
    {name === 'arrow'  && <Path d="M4 12h15m-5-5 5 5-5 5" />}
    {name === 'calendar' && <><Rect x="4" y="5" width="16" height="16" rx="2" /><Path d="M8 3v4m8-4v4M4 10h16m-12 5 3 3 5-5" /></>}
    {name === 'image-plus' && <><Path d="M14 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-9M3 17l6-6 5 5 3-3 4 4M19 1v6m-3-3h6" /><Circle cx="8" cy="7" r="1" /></>}
    {name === 'check'  && <Path d="m5 12 4 4L19 6" />}
  </Svg>;
}
