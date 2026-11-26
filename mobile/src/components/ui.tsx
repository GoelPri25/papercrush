import type { ReactNode } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View, type ViewStyle } from 'react-native';

import { minTouch, radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

export function Chip({ label, selected, onPress, accessibilityHint }: {
  label: string;
  selected?: boolean;
  onPress?: () => void;
  accessibilityHint?: string;
}) {
  const { c } = useTheme();
  const body = (
    <Text style={[styles.chipText, { color: selected ? c.primaryText : c.chipText }]} numberOfLines={1}>
      {label}
    </Text>
  );
  const style = [styles.chip, { backgroundColor: selected ? c.primary : c.chipBg }];
  if (!onPress) return <View style={style}>{body}</View>;
  return (
    <Pressable
      onPress={onPress}
      style={({ pressed }) => [style, styles.touchChip, pressed && { opacity: 0.8 }]}
      accessibilityRole="checkbox"
      accessibilityState={{ checked: !!selected }}
      accessibilityHint={accessibilityHint}>
      {body}
    </Pressable>
  );
}

export function Badge({ label, tone }: { label: string; tone: 'green' | 'red' | 'hypothesis' | 'neutral' }) {
  const { c } = useTheme();
  const map = {
    green: [c.greenBg, c.green],
    red: [c.redBg, c.red],
    hypothesis: [c.hypothesisBg, c.hypothesis],
    neutral: [c.surfaceMuted, c.textMuted],
  } as const;
  const [bg, fg] = map[tone];
  return (
    <View style={[styles.badge, { backgroundColor: bg }]}>
      <Text style={[type.tiny, { color: fg }]}>{label.toUpperCase()}</Text>
    </View>
  );
}

export function Button({ label, onPress, variant = 'primary', disabled, loading, style, labelColor, accessibilityHint }: {
  label: string;
  onPress: () => void;
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger';
  disabled?: boolean;
  loading?: boolean;
  style?: ViewStyle;
  /** Overrides the label colour when `style` changes the background. */
  labelColor?: string;
  accessibilityHint?: string;
}) {
  const { c } = useTheme();
  const bg = { primary: c.primary, secondary: c.secondary, ghost: 'transparent', danger: c.redBg }[variant];
  const fg = labelColor ?? { primary: c.primaryText, secondary: c.secondaryText, ghost: c.secondary, danger: c.red }[variant];
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled || loading}
      accessibilityRole="button"
      accessibilityState={{ disabled: !!(disabled || loading), busy: !!loading }}
      accessibilityHint={accessibilityHint}
      style={({ pressed }) => [
        styles.button,
        { backgroundColor: bg, borderColor: variant === 'ghost' ? c.border : bg },
        (disabled || pressed) && { opacity: disabled ? 0.45 : 0.85 },
        style,
      ]}>
      {loading ? <ActivityIndicator color={fg} /> : <Text style={[styles.buttonText, { color: fg }]}>{label}</Text>}
    </Pressable>
  );
}

export function Banner({ children }: { children: ReactNode }) {
  const { c } = useTheme();
  return (
    <View style={[styles.banner, { backgroundColor: c.surfaceMuted, borderColor: c.border }]} accessibilityRole="text">
      <Text style={[type.small, { color: c.textMuted }]}>{children}</Text>
    </View>
  );
}

export function CenteredState({ emoji, title, body, action }: {
  emoji: string;
  title: string;
  body?: string;
  action?: ReactNode;
}) {
  const { c } = useTheme();
  return (
    <View style={styles.centered}>
      <Text style={{ fontSize: 56 }} accessible={false}>{emoji}</Text>
      <Text style={[type.title, { color: c.text, textAlign: 'center' }]} accessibilityRole="header">{title}</Text>
      {body ? <Text style={[type.body, { color: c.textMuted, textAlign: 'center' }]}>{body}</Text> : null}
      {action}
    </View>
  );
}

export function LoadingState({ label }: { label: string }) {
  const { c } = useTheme();
  return (
    <View style={styles.centered} accessibilityLabel={label} accessibilityLiveRegion="polite">
      <ActivityIndicator size="large" color={c.primary} />
      <Text style={[type.body, { color: c.textMuted }]}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  chip: { borderRadius: radius.pill, paddingHorizontal: space.md, paddingVertical: 6, maxWidth: 260 },
  touchChip: { minHeight: minTouch, justifyContent: 'center', paddingHorizontal: space.lg },
  chipText: { fontSize: 13, fontWeight: '700' },
  badge: { alignSelf: 'flex-start', borderRadius: radius.sm, paddingHorizontal: 6, paddingVertical: 2 },
  button: {
    minHeight: minTouch,
    borderRadius: radius.pill,
    paddingHorizontal: space.xl,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1.5,
  },
  buttonText: { fontSize: 16, fontWeight: '800' },
  banner: { borderRadius: radius.md, borderWidth: 1, padding: space.md },
  centered: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: space.md, padding: space.xl },
});
