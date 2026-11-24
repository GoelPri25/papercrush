/**
 * A generated "profile photo" for a paper (no external images): a flat accent colour with a
 * simple white motif for its field (graph, tokens, coarse-to-fine squares, molecule chain,
 * robot grid), plus a year/venue tag. Deterministic per paper.
 */
import { StyleSheet, Text, View, type DimensionValue } from 'react-native';

import type { Paper } from '@/models/paper';
import { font } from '@/theme/tokens';

const ACCENTS = ['#4545C2', '#D7335A', '#0F6B4A', '#7A3FC4', '#B4441A', '#0E6A85'] as const;

type Motif = 'graph' | 'tokens' | 'scales' | 'chain' | 'grid' | 'orbits';

const MOTIFS: [RegExp, Motif][] = [
  // Word boundaries: "gene" must not match "generation".
  [/\b(protein|molecul\w*|genes?|genom\w*|bio\w*|cells?|drugs?|rna|dna)\b/i, 'chain'],
  [/\b(robot\w*|control|reinforcement|agents?|policy|manipulat\w*)\b/i, 'grid'],
  [/graph|node|link prediction|network analysis|gnn/i, 'graph'],
  [/image|vision|diffusion|video|visual|pixel|segment/i, 'scales'],
  [/language|text|token|bert|transformer|speech|translation|llm|reasoning/i, 'tokens'],
];

export function hashString(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return h >>> 0;
}

/** The paper's accent colour (cover, avatar dot, "ME" pill). */
export function accentFor(p: Pick<Paper, 'id'>): string {
  return ACCENTS[hashString(p.id) % ACCENTS.length];
}

export function motifFor(p: Pick<Paper, 'title' | 'topics'>): Motif {
  const hay = `${p.title} ${p.topics.join(' ')}`;
  return MOTIFS.find(([re]) => re.test(hay))?.[1] ?? 'orbits';
}

const W = (a: number) => `rgba(255,255,255,${a})`;

function Box({ l, t, s, a, r = 4, dashed }: { l: DimensionValue; t: number; s: number; a: number; r?: number; dashed?: boolean }) {
  return (
    <View
      style={[
        styles.abs,
        { left: l, top: t, width: s, height: s, borderRadius: r },
        dashed ? { borderWidth: 2, borderStyle: 'dashed', borderColor: W(0.75) } : { backgroundColor: W(a) },
      ]}
    />
  );
}

function Line({ l, t, w, deg }: { l: DimensionValue; t: number; w: number; deg: number }) {
  return (
    <View
      style={[
        styles.abs,
        { left: l, top: t, width: w, height: 2, backgroundColor: W(0.45), transform: [{ rotate: `${deg}deg` }], transformOrigin: 'left' },
      ]}
    />
  );
}

function MotifArt({ motif, h }: { motif: Motif; h: number }) {
  const mid = h * 0.58; // below the year/venue tag
  switch (motif) {
    case 'tokens':
      return (
        <>
          {[0.9, 0.65, 0.45, 0.3].map((a, i) => (
            <Box key={i} l={`${38 + i * 8}%`} t={mid - 14} s={24} a={a} />
          ))}
          <Box l="70%" t={mid - 14} s={24} a={0} dashed />
        </>
      );
    case 'scales':
      return (
        <>
          <Box l="30%" t={mid - 8} s={18} a={0.35} />
          <Box l="40%" t={mid - 18} s={36} a={0.5} r={6} />
          <Box l="55%" t={mid - 30} s={60} a={0.75} r={8} />
        </>
      );
    case 'graph':
      return (
        <>
          <Line l="22%" t={mid - 20} w={110} deg={18} />
          <Line l="22%" t={mid - 20} w={140} deg={-6} />
          <Line l="48%" t={mid + 12} w={100} deg={-30} />
          <Box l="20%" t={mid - 28} s={16} a={1} r={8} />
          <Box l="47%" t={mid + 4} s={14} a={0.8} r={7} />
          <Box l="56%" t={mid - 34} s={14} a={0.8} r={7} />
          <View style={[styles.abs, styles.ring, { left: '72%', top: mid - 30 }]} />
        </>
      );
    case 'chain':
      return (
        <>
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <Box key={i} l={`${24 + i * 9}%`} t={mid - 10 + (i % 2 ? 14 : -14)} s={20} a={i % 2 ? 0.55 : 0.85} r={10} />
          ))}
        </>
      );
    case 'grid':
      return (
        <>
          {[0, 1, 2].flatMap((r) =>
            [0, 1, 2, 3].map((col) => (
              <Box key={`${r}-${col}`} l={`${34 + col * 8}%`} t={mid - 30 + r * 22} s={14} a={(r + col) % 3 === 0 ? 0.9 : 0.35} r={3} />
            )),
          )}
        </>
      );
    default:
      return (
        <>
          <Box l="35%" t={mid - 36} s={72} a={0.18} r={36} />
          <Box l="52%" t={mid - 12} s={24} a={0.7} r={12} />
          <Box l="30%" t={mid + 10} s={12} a={0.9} r={6} />
        </>
      );
  }
}

export function PaperGraphic({ paper, height = 140 }: { paper: Paper; height?: number }) {
  const tag = [paper.publication_year, paper.venue].filter(Boolean).join(' · ');
  return (
    <View
      style={{ height, backgroundColor: accentFor(paper), overflow: 'hidden' }}
      accessible={false}
      importantForAccessibility="no-hide-descendants">
      <View style={[styles.abs, styles.blob]} />
      <MotifArt motif={motifFor(paper)} h={height} />
      {tag ? (
        <View style={styles.tag}>
          <Text style={styles.tagText} numberOfLines={1}>
            {tag}
          </Text>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  abs: { position: 'absolute' },
  blob: { width: 150, height: 150, borderRadius: 75, backgroundColor: W(0.12), left: -40, top: -50 },
  ring: { width: 22, height: 22, borderRadius: 11, borderWidth: 3, borderColor: '#FFFFFF' },
  tag: {
    position: 'absolute',
    right: 12,
    top: 12,
    maxWidth: '70%',
    backgroundColor: 'rgba(255,255,255,0.94)',
    borderRadius: 999,
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  tagText: { color: '#1D1B2E', fontSize: 12, fontFamily: font.bold },
});
