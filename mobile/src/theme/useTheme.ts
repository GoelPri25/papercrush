import { useColorScheme } from 'react-native';

import { colors, type ThemeColors } from './tokens';

export function useTheme(): { c: ThemeColors; dark: boolean } {
  const dark = useColorScheme() === 'dark';
  return { c: dark ? colors.dark : colors.light, dark };
}
