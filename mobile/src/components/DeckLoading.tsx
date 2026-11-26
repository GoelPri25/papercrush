/**
 * Playful "what's happening" list while a deck is being built. Deliberately light on how it
 * works; the server doesn't stream progress, so lines advance on a timer and the last one
 * stays until the deck arrives.
 */
import { useEffect, useState } from 'react';
import { ActivityIndicator, StyleSheet, Text, View } from 'react-native';

import { font, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

const STEP_MS = 2500;

export function deckSteps(query?: string): [string, string][] {
  const q = query?.trim();
  return [
    ['💭', q ? `Reading your vibe: “${q}”` : 'Reading your vibe'],
    ['🔭', 'Searching among millions of papers'],
    ['💘', 'Finding the ones that are your type'],
    ['☕', 'Getting the tea on each one'],
    ['💌', 'Lining up your matches'],
  ];
}

export function DeckLoading({
  query,
  progress,
  onRetry,
}: {
  query?: string;
  /** Set once the deck is in: fact sheets written for its top cards so far. */
  progress?: { done: number; total: number } | null;
  onRetry?: () => void;
}) {
  const { c } = useTheme();
  const steps = deckSteps(query);
  if (progress) {
    steps[steps.length - 1] = ['📝', `Writing fact sheets for your top ${progress.total} cards (${progress.done}/${progress.total})`];
  }
  // If the top cards take unusually long (e.g. the free AI quota is out), offer a way out.
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!progress) return;
    const t = setTimeout(() => setSlow(true), 90_000);
    return () => clearTimeout(t);
  }, [!!progress]); // eslint-disable-line react-hooks/exhaustive-deps
  const [at, setAt] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setAt((i) => Math.min(i + 1, steps.length - 1)), STEP_MS);
    return () => clearInterval(timer);
  }, [steps.length]);
  // Once the deck is in, jump to the last step (the fact-sheet count).
  const shown = progress ? steps.length - 1 : at;

  return (
    <View style={[styles.wrap, { backgroundColor: c.background }]}>
      <ActivityIndicator size="large" color={c.primary} />
      <View style={styles.list} accessibilityLiveRegion="polite" accessibilityLabel={steps[shown][1]}>
        {steps.slice(0, shown + 1).map(([emoji, text], i) => {
          const current = i === shown;
          return (
            <View key={text} style={styles.row}>
              <Text style={styles.emoji} accessible={false}>
                {current ? emoji : '✓'}
              </Text>
              <Text
                style={[
                  type.body,
                  { flex: 1, color: current ? c.text : c.textMuted, fontFamily: current ? font.semibold : font.body },
                ]}>
                {text}
                {current ? '…' : ''}
              </Text>
            </View>
          );
        })}
      </View>
      {slow && onRetry ? (
        <Text style={[type.small, { color: c.textMuted, textAlign: 'center' }]}>
          This is taking longer than usual (the free AI quota may be busy).{' '}
          <Text style={{ color: c.primary, fontFamily: font.semibold }} onPress={onRetry} accessibilityRole="button">
            Try again
          </Text>
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { flex: 1, justifyContent: 'center', padding: space.xl, gap: space.xl },
  list: { gap: space.sm, alignSelf: 'center', maxWidth: 420, width: '100%' },
  row: { flexDirection: 'row', alignItems: 'flex-start', gap: space.sm },
  emoji: { fontSize: 18, width: 26, textAlign: 'center' },
});
