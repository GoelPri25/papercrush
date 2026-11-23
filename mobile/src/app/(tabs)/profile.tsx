import { router } from 'expo-router';
import { Alert, ScrollView, StyleSheet, Text, View } from 'react-native';

import { Section } from '@/components/CardBody';
import { Banner, Button, Chip } from '@/components/ui';
import { INTERESTS } from '@/data';
import { useApp } from '@/state/AppStore';
import { radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

export default function Profile() {
  const { c } = useTheme();
  const app = useApp();
  const { interactions, matches } = app.library;
  const recent = [...interactions].reverse().slice(0, 30);

  const confirmClear = () =>
    Alert.alert('Clear all data?', 'This deletes your matches, swipe history and interests from this device.', [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Clear everything',
        style: 'destructive',
        onPress: async () => {
          await app.clearAllData();
          router.replace('/welcome');
        },
      },
    ]);

  return (
    <ScrollView style={{ backgroundColor: c.background }} contentContainerStyle={styles.wrap}>
      <Section title="My interests" emoji="✨">
        <View style={styles.chips}>
          {INTERESTS.filter((i) => app.prefs.interests.includes(i.key)).map((i) => (
            <Chip key={i.key} label={`${i.emoji} ${i.label}`} />
          ))}
        </View>
        <Button label="Edit interests" variant="ghost" onPress={() => router.push('/interests?edit=1')} />
      </Section>

      <Section title="Looking for" emoji="🔭">
        <Text style={[type.body, { color: c.text }]}>{app.prefs.lookingFor || 'Just browsing'}</Text>
        <Button label="Change" variant="ghost" onPress={() => router.push('/looking-for?edit=1')} />
      </Section>

      <Section title="Paper source" emoji="🗂️">
        <Banner>
          {app.repository.label}.{' '}
          {app.repository.kind === 'bundled'
            ? 'Titles, authors and links are real OpenAlex records; profiles quote their abstracts. Set EXPO_PUBLIC_API_URL to use the live server.'
            : 'Results come live from the PaperCrush server (OpenAlex).'}
        </Banner>
      </Section>

      <Section title="My activity" emoji="🧾">
        <Text style={[type.small, { color: c.textMuted }]}>
          Stored only on this device: {matches.length} matches, {interactions.length} swipes. Passes are
          skips, not dislikes.
        </Text>
        {recent.map((i, idx) => (
          <View key={`${i.paperId}-${i.at}-${idx}`} style={[styles.item, { backgroundColor: c.surface }]}>
            <Text style={[type.small, { color: c.text, flex: 1 }]} numberOfLines={2}>
              {i.decision === 'match' ? '💘' : '👋'} {i.title}
            </Text>
            <Button
              label="Forget"
              variant="ghost"
              onPress={() => app.removeMatch(i.paperId)}
              accessibilityHint="Deletes this paper from your history and matches"
            />
          </View>
        ))}
      </Section>

      <Button label="Clear all my data" variant="danger" onPress={confirmClear} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  wrap: { padding: space.lg, gap: space.xl },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.xs },
  item: { flexDirection: 'row', alignItems: 'center', gap: space.sm, borderRadius: radius.md, paddingLeft: space.md },
});
