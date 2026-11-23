/** A deterministic, generated "profile photo" for a paper (no external images). */
import { LinearGradient } from 'expo-linear-gradient';
import { StyleSheet, Text, View } from 'react-native';

import type { Paper } from '@/models/paper';

const GRADIENTS: [string, string][] = [
  ['#FF5A7A', '#5B5BD6'],
  ['#FF8A5B', '#FF5A7A'],
  ['#5B5BD6', '#2BB3C0'],
  ['#8B5CF6', '#FF5A7A'],
  ['#1FA67A', '#5B5BD6'],
  ['#F59E0B', '#EF4472'],
];

const EMOJI: [RegExp, string][] = [
  [/protein|molecul|gene|bio|cell|drug/i, '🧬'],
  [/robot|control|reinforcement|agent|policy/i, '🤖'],
  [/graph|network analysis|node|link prediction/i, '🕸️'],
  [/image|vision|diffusion|video|visual|pixel/i, '🎨'],
  [/language|text|bert|transformer|token|speech|translation/i, '💬'],
  [/neural|learning|deep/i, '🧠'],
];

export function hashString(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return h >>> 0;
}

export function emojiFor(p: Pick<Paper, 'title' | 'topics'>): string {
  const hay = `${p.title} ${p.topics.join(' ')}`;
  return EMOJI.find(([re]) => re.test(hay))?.[1] ?? '📄';
}

export function PaperGraphic({ paper, height = 140 }: { paper: Paper; height?: number }) {
  const h = hashString(paper.id);
  const [a, b] = GRADIENTS[h % GRADIENTS.length];
  const bubbles = [0, 1, 2, 3].map((i) => {
    const v = (h >>> (i * 7)) & 0x7f;
    return { size: 30 + (v % 70), left: `${(v * 7) % 90}%` as const, top: `${(v * 13) % 70}%` as const };
  });
  return (
    <View style={{ height }} accessible={false} importantForAccessibility="no-hide-descendants">
      <LinearGradient colors={[a, b]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={StyleSheet.absoluteFill} />
      {bubbles.map((bub, i) => (
        <View
          key={i}
          style={[
            styles.bubble,
            { width: bub.size, height: bub.size, borderRadius: bub.size / 2, left: bub.left, top: bub.top },
          ]}
        />
      ))}
      <View style={styles.center}>
        <Text style={styles.emoji}>{emojiFor(paper)}</Text>
        {paper.publication_year ? <Text style={styles.year}>est. {paper.publication_year}</Text> : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  bubble: { position: 'absolute', backgroundColor: 'rgba(255,255,255,0.16)' },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  emoji: { fontSize: 52 },
  year: { color: '#fff', fontWeight: '800', fontSize: 12, letterSpacing: 1, marginTop: 2, opacity: 0.9 },
});
