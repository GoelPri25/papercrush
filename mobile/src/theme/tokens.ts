/** Design tokens. Components read colours through useTheme(), never hard-coded. */
export const palette = {
  coral: '#FF5A7A',
  coralDeep: '#E23E61',
  indigo: '#5B5BD6',
  indigoDeep: '#4141B8',
  mint: '#1FA67A',
  amber: '#C77700',
  white: '#FFFFFF',
} as const;

type ColorName =
  | 'background' | 'surface' | 'surfaceMuted' | 'border' | 'text' | 'textMuted'
  | 'primary' | 'primaryText' | 'secondary' | 'secondaryText' | 'match' | 'pass'
  | 'green' | 'greenBg' | 'red' | 'redBg' | 'hypothesis' | 'hypothesisBg'
  | 'chipBg' | 'chipText' | 'shadow';

const light: Record<ColorName, string> = {
  background: '#FFF8F9',
  surface: '#FFFFFF',
  surfaceMuted: '#F4F2FA',
  border: '#ECE7F2',
  text: '#1D1B2E',
  textMuted: '#5E5A72',
  primary: palette.coral,
  primaryText: palette.white,
  secondary: palette.indigo,
  secondaryText: palette.white,
  match: palette.coral,
  pass: '#6B6880',
  green: '#137A55',
  greenBg: '#E6F6EF',
  red: '#B3261E',
  redBg: '#FDECEA',
  hypothesis: '#7A5200',
  hypothesisBg: '#FFF4DC',
  chipBg: '#EEEDFC',
  chipText: palette.indigoDeep,
  shadow: '#2A1A40',
};

export type ThemeColors = Record<ColorName, string>;

const dark: ThemeColors = {
  background: '#14121F',
  surface: '#1F1C2E',
  surfaceMuted: '#29263B',
  border: '#36324A',
  text: '#F5F2FF',
  textMuted: '#B8B3CC',
  primary: '#FF7390',
  primaryText: '#1D0B12',
  secondary: '#8F8FF0',
  secondaryText: '#10103A',
  match: '#FF7390',
  pass: '#B8B3CC',
  green: '#6FDDB0',
  greenBg: '#173A2D',
  red: '#FF9C94',
  redBg: '#43201E',
  hypothesis: '#FFD27A',
  hypothesisBg: '#3D3015',
  chipBg: '#2E2C55',
  chipText: '#C9C9FF',
  shadow: '#000000',
};

export const colors = { light, dark };

export const space = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 } as const;
export const radius = { sm: 8, md: 14, lg: 22, pill: 999 } as const;
export const type = {
  hero: { fontSize: 30, fontWeight: '800' as const, lineHeight: 36 },
  title: { fontSize: 21, fontWeight: '800' as const, lineHeight: 26 },
  heading: { fontSize: 15, fontWeight: '800' as const, letterSpacing: 0.3 },
  body: { fontSize: 15, lineHeight: 21 },
  small: { fontSize: 13, lineHeight: 18 },
  tiny: { fontSize: 11, fontWeight: '700' as const, letterSpacing: 0.4 },
};
/** Minimum touch target (Android guideline: 48dp). */
export const minTouch = 48;
