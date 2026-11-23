import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button, Chip } from '@/components/ui';
import { INTERESTS } from '@/data';
import { hasIntent, intentQuery, MAX_INTENT_CHARS } from '@/lib/intent';
import { useApp } from '@/state/AppStore';
import { minTouch, radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

export default function LookingFor() {
  const { c } = useTheme();
  const { edit } = useLocalSearchParams<{ edit?: string }>();
  const { prefs, setLookingFor, finishOnboarding } = useApp();
  const [text, setText] = useState(prefs.lookingFor);

  const chosen = INTERESTS.filter((i) => prefs.interests.includes(i.key));
  const suggestions = (chosen.length ? chosen : INTERESTS).flatMap((i) => i.examples).slice(0, 6);
  const usable = hasIntent(text);

  const save = (value: string) => {
    setLookingFor(value);
    if (edit) {
      router.back();
    } else {
      finishOnboarding();
      router.replace('/discover');
    }
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: c.background }} edges={['bottom']}>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.wrap} keyboardShouldPersistTaps="handled">
          <Text style={[type.hero, { color: c.text }]} accessibilityRole="header">
            What are you looking for?
          </Text>
          <Text style={[type.body, { color: c.textMuted }]}>
            Describe it in your own words. We’ll find papers that match and tell you why each one showed up.
          </Text>
          <TextInput
            value={text}
            onChangeText={setText}
            placeholder="e.g. efficient attention for long documents"
            placeholderTextColor={c.textMuted}
            maxLength={MAX_INTENT_CHARS}
            multiline
            accessibilityLabel="What are you looking for"
            accessibilityHint="Papers in your deck will be chosen to match this text"
            style={[styles.input, { color: c.text, backgroundColor: c.surface, borderColor: c.border }]}
          />
          {text.length > 0 ? (
            <Text style={[type.small, { color: usable ? c.textMuted : c.red }]} accessibilityLiveRegion="polite">
              {usable
                ? `We’ll search for: ${intentQuery(text)}`
                : 'Add a topic or method so we know what to search for.'}
            </Text>
          ) : null}
          <Text style={[type.heading, { color: c.secondary, marginTop: space.md }]}>Need ideas?</Text>
          <View style={styles.chips}>
            {suggestions.map((s) => (
              <Chip key={s} label={s} selected={text === s} onPress={() => setText(s)} accessibilityHint="Fills in this example" />
            ))}
          </View>
        </ScrollView>
        <View style={styles.footer}>
          <Button label={edit ? 'Update my deck' : 'Find my matches'} onPress={() => save(text)} disabled={!usable} />
          <Button
            label="Just browsing"
            variant="ghost"
            onPress={() => save('')}
            accessibilityHint="Builds your deck from your interests only"
          />
        </View>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  wrap: { padding: space.xl, gap: space.md },
  input: {
    minHeight: minTouch * 2,
    borderWidth: 1,
    borderRadius: radius.md,
    padding: space.md,
    fontSize: 17,
    textAlignVertical: 'top',
  },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  footer: { padding: space.xl, gap: space.sm },
});
