import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button, Chip } from '@/components/ui';
import { INTERESTS } from '@/data';
import { useApp } from '@/state/AppStore';
import { space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

export default function Interests() {
  const { c } = useTheme();
  const { edit } = useLocalSearchParams<{ edit?: string }>();
  const { prefs, setInterests, finishOnboarding } = useApp();
  const [picked, setPicked] = useState<string[]>(prefs.interests);
  const toggle = (k: string) => setPicked((p) => (p.includes(k) ? p.filter((x) => x !== k) : [...p, k]));

  const done = () => {
    setInterests(picked);
    if (edit) {
      router.back();
    } else {
      finishOnboarding();
      router.replace('/discover');
    }
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.background }} edges={['bottom']}>
      <ScrollView contentContainerStyle={styles.wrap}>
        <Text style={[type.hero, { color: c.text }]} accessibilityRole="header">
          What’s your type?
        </Text>
        <Text style={[type.body, { color: c.textMuted }]}>
          Pick one or more topics. Your first deck mixes them. You can change this any time.
        </Text>
        <View style={styles.chips}>
          {INTERESTS.map((i) => (
            <Chip
              key={i.key}
              label={`${i.emoji}  ${i.label}`}
              selected={picked.includes(i.key)}
              onPress={() => toggle(i.key)}
            />
          ))}
        </View>
      </ScrollView>
      <View style={styles.footer}>
        <Button
          label={picked.length ? `Show me ${picked.length === 1 ? 'papers' : 'my mix'}` : 'Pick at least one'}
          onPress={done}
          disabled={picked.length === 0}
        />
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  wrap: { padding: space.xl, gap: space.md },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm, marginTop: space.md },
  footer: { padding: space.xl },
});
