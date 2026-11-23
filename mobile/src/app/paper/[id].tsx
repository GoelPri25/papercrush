import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useEffect, useState } from 'react';
import { ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { ProfileSections } from '@/components/ProfileSections';
import { Button, CenteredState, LoadingState } from '@/components/ui';
import type { Paper } from '@/models/paper';
import { useApp } from '@/state/AppStore';
import { isMatched } from '@/state/library';
import { space } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

export default function PaperDetail() {
  const { c } = useTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const app = useApp();
  const [paper, setPaper] = useState<Paper | null | undefined>(() => app.cachedPaper(id));
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (paper !== undefined) return;
    app.repository
      .getPaper(id)
      .then(setPaper)
      .catch((e: unknown) => setError(e instanceof Error ? e.message : 'Could not load paper'));
  }, [id, paper, app.repository]);

  if (error) return <CenteredState emoji="📡" title="Couldn't load this paper" body={error} />;
  if (paper === undefined) return <LoadingState label="Opening profile…" />;
  if (paper === null) return <CenteredState emoji="🫥" title="Paper not found" />;

  const matched = isMatched(app.library, paper.id);
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.background }} edges={['bottom']}>
      <Stack.Screen options={{ title: paper.title.length > 32 ? `${paper.title.slice(0, 32)}…` : paper.title }} />
      <ScrollView contentContainerStyle={styles.wrap}>
        <ProfileSections paper={paper} />
      </ScrollView>
      <View style={[styles.footer, { borderTopColor: c.border, backgroundColor: c.surface }]}>
        {matched ? (
          <Button label="Remove match" variant="ghost" style={{ flex: 1 }} onPress={() => app.removeMatch(paper.id)} />
        ) : (
          <Button
            label="💘 Match"
            style={{ flex: 1 }}
            onPress={() => {
              app.decide(paper, 'match', { algorithmVersion: 'detail-view', surface: 'detail' });
              router.back();
            }}
          />
        )}
        <Button label="Close" variant="ghost" onPress={() => router.back()} />
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  wrap: { padding: space.lg, paddingBottom: space.xxl },
  footer: { flexDirection: 'row', gap: space.sm, padding: space.md, borderTopWidth: StyleSheet.hairlineWidth },
});
