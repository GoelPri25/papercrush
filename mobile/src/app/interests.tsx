import { router, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button, Chip } from '@/components/ui';
import type { Topic } from '@/models/paper';
import { useApp } from '@/state/AppStore';
import { minTouch, radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

const MAX_TOPICS = 5;
const DEBOUNCE_MS = 350;

type Results = { query: string; topics: Topic[] } | { query: string; error: string };

export default function Interests() {
  const { c } = useTheme();
  const { edit } = useLocalSearchParams<{ edit?: string }>();
  const { prefs, setInterests, repository } = useApp();
  const [picked, setPicked] = useState<Topic[]>(prefs.interests);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<Results | null>(null);
  const loading = results?.query !== query.trim();

  // Topics come from OpenAlex's taxonomy (or the offline sample), searched as the user types.
  useEffect(() => {
    const q = query.trim();
    let alive = true;
    const timer = setTimeout(
      () =>
        repository
          .searchTopics(q)
          .then((topics) => alive && setResults({ query: q, topics }))
          .catch((e: unknown) =>
            alive && setResults({ query: q, error: e instanceof Error ? e.message : 'Topic search failed' }),
          ),
      q ? DEBOUNCE_MS : 0,
    );
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [query, repository]);

  const isPicked = (t: Topic) => picked.some((p) => p.id === t.id);
  const toggle = (t: Topic) =>
    setPicked((p) => (isPicked(t) ? p.filter((x) => x.id !== t.id) : p.length < MAX_TOPICS ? [...p, t] : p));

  const done = () => {
    setInterests(picked);
    if (edit) {
      router.back();
    } else {
      router.push('/looking-for');
    }
  };

  const shown = results && 'topics' in results ? results.topics.filter((t) => !isPicked(t)) : [];

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.background }} edges={['bottom']}>
      <ScrollView contentContainerStyle={styles.wrap} keyboardShouldPersistTaps="handled">
        <Text style={[type.hero, { color: c.text }]} accessibilityRole="header">
          What’s your type?
        </Text>
        <Text style={[type.body, { color: c.textMuted }]}>
          Search any research field and pick up to {MAX_TOPICS}. You can change this any time.
        </Text>
        {picked.length ? (
          <View style={styles.chips} accessibilityLabel="Your picks">
            {picked.map((t) => (
              <Chip key={t.id} label={`✓ ${t.name}`} selected onPress={() => toggle(t)} accessibilityHint="Removes this interest" />
            ))}
          </View>
        ) : null}
        <TextInput
          value={query}
          onChangeText={setQuery}
          placeholder="Try “graph learning”, “proteins”, “robots”…"
          placeholderTextColor={c.textMuted}
          autoCorrect={false}
          returnKeyType="search"
          accessibilityLabel="Search research topics"
          style={[styles.input, { color: c.text, backgroundColor: c.surface, borderColor: c.border }]}
        />
        <Text style={[type.heading, { color: c.secondary }]}>
          {query.trim() ? 'Matching topics' : 'Popular topics'}
        </Text>
        {loading ? (
          <ActivityIndicator color={c.secondary} accessibilityLabel="Searching topics" />
        ) : results && 'error' in results ? (
          <Text style={[type.small, { color: c.red }]} accessibilityLiveRegion="polite">
            {results.error}
          </Text>
        ) : shown.length === 0 ? (
          <Text style={[type.small, { color: c.textMuted }]} accessibilityLiveRegion="polite">
            No topics found. Try a broader word.
          </Text>
        ) : (
          <View style={styles.chips}>
            {shown.map((t) => (
              <Chip
                key={t.id}
                label={t.field ? `${t.name} · ${t.field}` : t.name}
                onPress={() => toggle(t)}
                accessibilityHint={picked.length >= MAX_TOPICS ? `You can pick up to ${MAX_TOPICS}` : 'Adds this interest'}
              />
            ))}
          </View>
        )}
      </ScrollView>
      <View style={styles.footer}>
        <Button
          label={picked.length ? (edit ? 'Save interests' : 'Next') : 'Pick at least one'}
          onPress={done}
          disabled={picked.length === 0}
        />
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  wrap: { padding: space.xl, gap: space.md },
  input: { minHeight: minTouch, borderWidth: 1, borderRadius: radius.md, paddingHorizontal: space.md, fontSize: 17 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  footer: { padding: space.xl },
});
