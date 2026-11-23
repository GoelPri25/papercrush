import { LinearGradient } from 'expo-linear-gradient';
import { router } from 'expo-router';
import { StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/ui';
import { palette, space, type } from '@/theme/tokens';

export default function Welcome() {
  return (
    <LinearGradient colors={[palette.coral, palette.indigo]} style={{ flex: 1 }}>
      <SafeAreaView style={styles.safe}>
        <View style={styles.top}>
          <Text style={styles.logo} accessible={false}>📄💘</Text>
          <Text style={[type.hero, styles.white]} accessibilityRole="header">PaperCrush</Text>
          <Text style={[type.body, styles.white, styles.tagline]}>
            Swipe through real research papers. Each one introduces itself, and every claim is checked
            against its abstract.
          </Text>
        </View>
        <View style={styles.steps}>
          {[
            ['👉', 'Swipe right to match and save'],
            ['👈', 'Swipe left to pass (just a skip)'],
            ['👆', 'Tap a card for the full profile'],
          ].map(([e, t]) => (
            <Text key={t} style={[type.body, styles.white]}>
              {e}  {t}
            </Text>
          ))}
        </View>
        <Button
          label="Let's find my type"
          variant="secondary"
          onPress={() => router.push('/interests')}
          accessibilityHint="Choose research interests"
          style={{ backgroundColor: '#fff', borderColor: '#fff' }}
        />
      </SafeAreaView>
    </LinearGradient>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, padding: space.xl, justifyContent: 'space-between' },
  top: { marginTop: space.xxl * 2, gap: space.md },
  logo: { fontSize: 56 },
  white: { color: '#fff' },
  tagline: { opacity: 0.95, fontSize: 17, lineHeight: 24 },
  steps: { gap: space.sm },
});
