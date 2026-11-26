import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/ui';
import { hasIntent, MAX_INTENT_CHARS } from '@/lib/intent';
import { useApp } from '@/state/AppStore';
import { minTouch, radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

export default function LookingFor() {
  const { c } = useTheme();
  const { edit } = useLocalSearchParams<{ edit?: string }>();
  const { prefs, setLookingFor, finishOnboarding } = useApp();
  // From the welcome page it starts empty (the placeholder shows an example); coming back
  // from the deck or Profile to change it, it shows what you typed before.
  const [text, setText] = useState(edit ? prefs.lookingFor : '');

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
          {text.length > 0 && !usable ? (
            <Text style={[type.small, { color: c.red }]} accessibilityLiveRegion="polite">
              Tell us a little more so we know what to look for.
            </Text>
          ) : null}
        </ScrollView>
        <View style={styles.footer}>
          <Button label={edit ? 'Update my deck' : 'Find my matches'} onPress={() => save(text)} disabled={!usable} />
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
  footer: { padding: space.xl, gap: space.sm },
});
