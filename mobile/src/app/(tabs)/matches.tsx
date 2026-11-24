import { router } from 'expo-router';
import { FlatList, Pressable, StyleSheet, Text, View } from 'react-native';

import { Button, CenteredState } from '@/components/ui';
import { accentFor } from '@/components/PaperGraphic';
import { useApp } from '@/state/AppStore';
import { radius, space, type, font } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

export default function Matches() {
  const { c } = useTheme();
  const { library, removeMatch } = useApp();
  if (library.matches.length === 0)
    return (
      <CenteredState
        emoji="💌"
        title="No matches yet"
        body="Swipe right on a paper you like and it lands here."
        action={<Button label="Start swiping" onPress={() => router.push('/discover')} />}
      />
    );
  return (
    <FlatList
      style={{ backgroundColor: c.background }}
      data={library.matches}
      keyExtractor={(m) => m.paper.id}
      contentContainerStyle={{ padding: space.lg, gap: space.md }}
      renderItem={({ item: { paper } }) => (
        <View style={[styles.row, { backgroundColor: c.surface }]}>
          <Pressable
            style={styles.main}
            onPress={() => router.push({ pathname: '/paper/[id]', params: { id: paper.id } })}
            accessibilityRole="button"
            accessibilityHint="Opens the full profile">
            <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: accentFor(paper) }} accessible={false} />
            <View style={{ flex: 1, gap: 2 }}>
              <Text style={[type.body, { color: c.text, fontFamily: font.bold }]} numberOfLines={2}>
                {paper.title}
              </Text>
              <Text style={[type.small, { color: c.textMuted }]} numberOfLines={2}>
                {paper.profile.personality?.about_me.text ?? paper.venue ?? ''}
              </Text>
            </View>
          </Pressable>
          <Button
            label="Remove"
            variant="ghost"
            onPress={() => removeMatch(paper.id)}
            accessibilityHint={`Removes ${paper.title} from your matches`}
          />
        </View>
      )}
    />
  );
}

const styles = StyleSheet.create({
  row: { borderRadius: radius.md, padding: space.md, gap: space.sm },
  main: { flexDirection: 'row', gap: space.md, alignItems: 'center' },
});
