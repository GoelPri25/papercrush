import { router } from 'expo-router';
import { useRef } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { CardPlaceholder, SwipeCard, type SwipeCardHandle } from '@/components/SwipeCard';
import { Button, CenteredState, LoadingState } from '@/components/ui';
import { useDeck } from '@/hooks/useDeck';
import { useApp } from '@/state/AppStore';
import { currentId, deckSummary, isFinished } from '@/state/deck';
import { minTouch, radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

function RoundButton({ glyph, label, onPress, disabled, color, big }: {
  glyph: string;
  label: string;
  onPress: () => void;
  disabled?: boolean;
  color: string;
  big?: boolean;
}) {
  const { c } = useTheme();
  const size = big ? 68 : 52;
  return (
    <Pressable
      onPress={onPress}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!disabled }}
      style={({ pressed }) => [
        styles.round,
        { width: size, height: size, borderColor: color, backgroundColor: c.surface, opacity: disabled ? 0.35 : pressed ? 0.7 : 1 },
      ]}>
      <Text style={{ fontSize: big ? 28 : 20, color }}>{glyph}</Text>
    </Pressable>
  );
}

export default function Discover() {
  const { c } = useTheme();
  const { load, deck, byId, decide, undo, reload } = useDeck();
  const { prefs } = useApp();
  const editIntent = () => router.push('/looking-for?edit=1');
  const intentPill = (
    <Pressable
      onPress={editIntent}
      accessibilityRole="button"
      accessibilityLabel={prefs.lookingFor ? `Looking for ${prefs.lookingFor}. Edit` : 'Just browsing. Tell us what you are looking for'}
      style={({ pressed }) => [styles.pill, { backgroundColor: c.chipBg, opacity: pressed ? 0.75 : 1 }]}>
      <Text style={[type.small, { color: c.chipText, fontWeight: '700', flexShrink: 1 }]} numberOfLines={1}>
        {prefs.lookingFor ? `🔭 ${prefs.lookingFor}` : '🔭 Just browsing · tell us what you want'}
      </Text>
      <Text style={[type.small, { color: c.chipText }]} accessible={false}>✎</Text>
    </Pressable>
  );
  const cardRef = useRef<SwipeCardHandle>(null);

  if (load.status === 'loading') return <LoadingState label="Finding papers you might like…" />;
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
        <Button label="Shuffle a new deck" variant="ghost" onPress={reload} />
        <Button label="Look for something else" variant="ghost" onPress={editIntent} />
      </ScrollView>
    );
  }

  const id = currentId(deck)!;
  const top = byId.get(id)!;
  const next = byId.get(deck.ids[deck.index + 1] ?? '');
  const open = () => router.push({ pathname: '/paper/[id]', params: { id } });

  return (
    <View style={[styles.screen, { backgroundColor: c.background }]}>
      {intentPill}
      <Text style={[type.tiny, { color: c.textMuted, textAlign: 'center' }]} accessibilityLiveRegion="polite">
        {deck.index + 1} / {deck.ids.length} · {load.result.sourceLabel.toUpperCase()}
      </Text>
      {load.result.rankingNotice ? (
        <Text style={[type.tiny, { color: c.hypothesis, textAlign: 'center', marginHorizontal: space.lg }]}>
          {load.result.rankingNotice}
        </Text>
      ) : null}
      <View style={styles.stack}>
        {next ? <CardPlaceholder key={`n-${next.id}`} paper={next} /> : null}
        <SwipeCard key={top.id} ref={cardRef} paper={top} onDecision={decide} onOpen={open} />
      </View>
      <View style={styles.controls}>
        <RoundButton glyph="✕" label="Pass" color={c.pass} onPress={() => cardRef.current?.swipe('pass')} big />
        <RoundButton glyph="↺" label="Undo last swipe" color={c.secondary} onPress={undo} disabled={deck.history.length === 0} />
        <RoundButton glyph="ⓘ" label="Open full profile" color={c.secondary} onPress={open} />
        <RoundButton glyph="♥" label="Match and save" color={c.match} onPress={() => cardRef.current?.swipe('match')} big />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, paddingTop: space.sm },
  stack: { flex: 1, margin: space.lg, marginTop: space.sm },
  controls: { flexDirection: 'row', justifyContent: 'space-evenly', alignItems: 'center', paddingBottom: space.lg },
  round: { borderRadius: radius.pill, borderWidth: 2, alignItems: 'center', justifyContent: 'center', minWidth: minTouch },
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
