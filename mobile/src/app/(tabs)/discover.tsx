import { router } from 'expo-router';
import { useRef } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { CardPlaceholder, SwipeCard, type SwipeCardHandle } from '@/components/SwipeCard';
import { DeckLoading } from '@/components/DeckLoading';
import { Button, CenteredState } from '@/components/ui';
import { useDeck } from '@/hooks/useDeck';
import { useApp } from '@/state/AppStore';
import { currentId, deckSummary, isFinished } from '@/state/deck';
import { font, minTouch, radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

function RoundButton({ glyph, label, onPress, disabled, color, big, filled }: {
  glyph: string;
  label: string;
  onPress: () => void;
  disabled?: boolean;
  color: string;
  big?: boolean;
  filled?: boolean;
}) {
  const { c } = useTheme();
  const size = big ? 56 : 44;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!disabled }}
      style={({ pressed }) => [
        styles.round,
        {
          width: size,
          height: size,
          borderColor: color,
          backgroundColor: filled ? color : c.surface,
          opacity: disabled ? 0.35 : pressed ? 0.7 : 1,
          shadowColor: c.shadow,
        },
      ]}>
      <Text style={{ fontSize: big ? 24 : 17, color: filled ? c.primaryText : color, fontWeight: '900' }}>{glyph}</Text>
    </Pressable>
  );
}

export default function Discover() {
  const { c } = useTheme();
  const insets = useSafeAreaInsets();
  const { load, deck, byId, decide, undo, reload } = useDeck();
  const app = useApp();
  const { prefs } = app;
  const editIntent = () => router.push('/looking-for?edit=1');
  const intentPill = (
    <Pressable
      onPress={editIntent}
      accessibilityRole="button"
      accessibilityLabel={prefs.lookingFor ? `Looking for ${prefs.lookingFor}. Edit` : 'Just browsing. Tell us what you are looking for'}
      style={({ pressed }) => [styles.pill, { backgroundColor: c.chipBg, opacity: pressed ? 0.75 : 1 }]}>
      <Text style={[type.small, { color: c.chipText, fontFamily: font.semibold, flexShrink: 1 }]} numberOfLines={1}>
        {prefs.lookingFor ? `🔭 ${prefs.lookingFor}` : '🔭 Just browsing · tell us what you want'}
      </Text>
      <Text style={[type.small, { color: c.chipText }]} accessible={false}>✎</Text>
    </Pressable>
  );
  const cardRef = useRef<SwipeCardHandle>(null);

  if (load.status === 'loading') return <DeckLoading query={prefs.lookingFor} />;
  if (load.status === 'error')
    return (
      <CenteredState emoji="📡" title="Couldn't load papers" body={load.message} action={<Button label="Try again" onPress={reload} />} />
    );
  if (deck.ids.length === 0)
    return (
      <CenteredState
        emoji="🫥"
        title="No new papers right now"
        body="No unseen papers match right now. Try describing it differently."
        action={<Button label="Change what I'm looking for" onPress={editIntent} />}
      />
    );

  if (isFinished(deck)) {
    const s = deckSummary(deck);
    return (
      <ScrollView contentContainerStyle={styles.summary}>
        <Text style={{ fontSize: 56, textAlign: 'center' }} accessible={false}>🎉</Text>
        <Text style={[type.title, { color: c.text, textAlign: 'center' }]} accessibilityRole="header">
          Deck complete!
        </Text>
        <Text style={[type.body, { color: c.textMuted, textAlign: 'center' }]}>
          You met {s.seen} papers: {s.matched.length} matches, {s.passed} passes.
        </Text>
        {s.matched.map((id) => (
          <Text key={id} style={[type.body, { color: c.text }]} numberOfLines={2}>
            💘 {byId.get(id)?.title}
          </Text>
        ))}
        <Button label="See my matches" onPress={() => router.push('/matches')} />
        <Button label="Undo last swipe" variant="ghost" onPress={undo} />
        <Button label="Next deck" variant="ghost" onPress={reload} />
        <Button label="Look for something else" variant="ghost" onPress={editIntent} />
      </ScrollView>
    );
  }

  const id = currentId(deck)!;
  const top = byId.get(id)!;
  const next = byId.get(deck.ids[deck.index + 1] ?? '');
  const open = () => router.push({ pathname: '/paper/[id]', params: { id } });

  return (
    <View style={[styles.screen, { backgroundColor: c.background, paddingTop: insets.top + space.sm }]}>
      <View style={styles.topBar}>
        <Text style={[styles.wordmark, { color: c.text }]} accessibilityRole="header">
          Paper<Text style={{ color: c.primary }}>Crush</Text>
        </Text>
        <Text style={[styles.counter, { color: c.textMuted }]} accessibilityLiveRegion="polite" numberOfLines={1}>
          {deck.index + 1} / {deck.ids.length}
          {app.repository.kind === 'api' ? ' · Live' : ' · Offline sample'}
        </Text>
      </View>
      {intentPill}
      {load.result.rankingNotice ? (
        <Text style={[type.tiny, { color: c.hypothesis, textAlign: 'center', marginHorizontal: space.lg }]}>
          {load.result.rankingNotice}
        </Text>
      ) : null}
      <View style={styles.stack}>
        {next ? <CardPlaceholder key={`n-${next.id}`} paper={next} /> : null}
        <SwipeCard key={top.id} ref={cardRef} paper={top} onDecision={decide} onOpen={open} />
      </View>
      {/* Compact controls in a slim strip under the card, so the card gets the height. */}
      <View style={styles.controls} pointerEvents="box-none">
        <RoundButton glyph="✕" label="Pass" color={c.pass} onPress={() => cardRef.current?.swipe('pass')} big />
        <RoundButton glyph="↺" label="Undo last swipe" color={c.secondary} onPress={undo} disabled={deck.history.length === 0} />
        <RoundButton glyph="ⓘ" label="Open full profile" color={c.secondary} onPress={open} />
        <RoundButton glyph="♥" label="Match and save" color={c.match} onPress={() => cardRef.current?.swipe('match')} big filled />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  topBar: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.md,
    paddingHorizontal: space.lg,
    marginBottom: space.sm,
  },
  wordmark: { fontFamily: font.display, fontSize: 22 },
  counter: { fontFamily: font.semibold, fontSize: 12, flexShrink: 1, textAlign: 'right' },
  stack: { flex: 1, marginHorizontal: space.md, marginTop: space.xs, marginBottom: 66 },
  controls: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 5,
    flexDirection: 'row',
    justifyContent: 'center',
    alignItems: 'center',
    gap: 22,
  },
  round: {
    borderRadius: radius.pill,
    borderWidth: 2,
    alignItems: 'center',
    justifyContent: 'center',
    minWidth: minTouch,
    shadowOpacity: 0.12,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: 4 },
    elevation: 3,
  },
  summary: { padding: space.xl, gap: space.md },
  pill: {
    marginHorizontal: space.lg,
    marginBottom: space.xs,
    minHeight: 40,
    borderRadius: radius.pill,
    paddingHorizontal: space.lg,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
  },
});
