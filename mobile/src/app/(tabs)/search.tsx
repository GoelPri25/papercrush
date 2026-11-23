import { router } from 'expo-router';
import { useState } from 'react';
import { FlatList, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import { CenteredState, Chip, LoadingState } from '@/components/ui';
import type { DeckResult, SearchMode } from '@/models/paper';
import { useApp } from '@/state/AppStore';
import { isMatched } from '@/state/library';
import { minTouch, radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

const MODES: { key: SearchMode; label: string }[] = [
  { key: 'relevance', label: 'Best match' },
  { key: 'latest', label: 'Latest' },
  { key: 'most_cited', label: 'Most cited' },
];

type State = { status: 'idle' } | { status: 'loading' } | { status: 'error'; message: string } | { status: 'done'; result: DeckResult };

export default function Search() {
  const { c } = useTheme();
  const app = useApp();
  const [q, setQ] = useState('');
  const [mode, setMode] = useState<SearchMode>('relevance');
  const [state, setState] = useState<State>({ status: 'idle' });

  const run = async (m = mode) => {
    if (q.trim().length < 2) return;
    setState({ status: 'loading' });
    try {
      const result = await app.repository.search(q.trim(), m);
      app.rememberPapers(result.papers);
      setState({ status: 'done', result });
    } catch (e) {
      setState({ status: 'error', message: e instanceof Error ? e.message : 'Search failed' });
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: c.background }}>
      <View style={styles.bar}>
        <TextInput
          value={q}
          onChangeText={setQ}
          onSubmitEditing={() => run()}
          placeholder="e.g. graph neural networks"
          placeholderTextColor={c.textMuted}
          returnKeyType="search"
          accessibilityLabel="Search papers"
          style={[styles.input, { color: c.text, backgroundColor: c.surface, borderColor: c.border }]}
        />
        <View style={styles.modes}>
          {MODES.map((m) => (
            <Chip
              key={m.key}
              label={m.label}
              selected={mode === m.key}
              onPress={() => {
                setMode(m.key);
                if (state.status === 'done') run(m.key);
              }}
            />
          ))}
        </View>
        {app.repository.kind === 'bundled' ? (
          <Text style={[type.tiny, { color: c.textMuted }]}>OFFLINE: SEARCHING THE BUNDLED SAMPLE OF REAL PAPERS</Text>
        ) : null}
      </View>
      {state.status === 'idle' ? (
        <CenteredState emoji="🔎" title="Who are you looking for?" body="Search by topic, method or title." />
      ) : state.status === 'loading' ? (
        <LoadingState label="Searching…" />
      ) : state.status === 'error' ? (
        <CenteredState emoji="📡" title="Search failed" body={state.message} />
      ) : state.result.papers.length === 0 ? (
        <CenteredState emoji="🫥" title="No papers found" body="Try fewer or broader words." />
      ) : (
        <FlatList
          data={state.result.papers}
          keyExtractor={(p) => p.id}
          contentContainerStyle={{ padding: space.lg, gap: space.md }}
          renderItem={({ item }) => (
            <Pressable
              onPress={() => router.push({ pathname: '/paper/[id]', params: { id: item.id } })}
              accessibilityRole="button"
              accessibilityHint="Opens the full profile"
              style={({ pressed }) => [styles.row, { backgroundColor: c.surface, opacity: pressed ? 0.8 : 1 }]}>
              <Text style={[type.body, { color: c.text, fontWeight: '800' }]} numberOfLines={2}>
                {isMatched(app.library, item.id) ? '💘 ' : ''}
                {item.title}
              </Text>
              <Text style={[type.small, { color: c.textMuted }]}>
                {[item.publication_year, item.venue].filter(Boolean).join(' · ')}
              </Text>
              {item.match ? (
                <Text style={[type.small, { color: c.text }]} numberOfLines={2}>
                  {item.match.text}
                </Text>
              ) : null}
            </Pressable>
          )}
        />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  bar: { padding: space.lg, gap: space.sm },
  input: { minHeight: minTouch, borderWidth: 1, borderRadius: radius.pill, paddingHorizontal: space.lg, fontSize: 16 },
  modes: { flexDirection: 'row', gap: space.xs, flexWrap: 'wrap' },
  row: { borderRadius: radius.md, padding: space.lg, gap: space.xs },
});
