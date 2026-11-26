/** Building blocks shared by the swipe card and the full profile (dating-app style). */
import { useState, type ReactNode } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import type { Claim } from '@/models/paper';
import { numberCaption, type Stat } from '@/lib/stats';
import { font, radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

/** Small all-caps section heading in an accent colour. */
export function Section({ title, color, children, gap = space.sm }: {
  title: string;
  color?: string;
  children: ReactNode;
  gap?: number;
}) {
  const { c } = useTheme();
  return (
    <View style={{ gap }}>
      <Text style={[styles.sectionTitle, { color: color ?? c.secondary }]} accessibilityRole="header">
        {title}
      </Text>
      {children}
    </View>
  );
}

/** A chat bubble "spoken" by the paper, with a little avatar dot. */
export function Bubble({ text, accent, numberOfLines, muted }: {
  text: string;
  accent: string;
  numberOfLines?: number;
  muted?: boolean;
}) {
  const { c } = useTheme();
  return (
    <View style={styles.bubbleRow}>
      <View style={[styles.avatar, { backgroundColor: accent }]} accessible={false} />
      <View style={[styles.bubble, { backgroundColor: muted ? c.surfaceMuted : c.surface }]}>
        <Text style={[type.body, { color: c.text }]} numberOfLines={numberOfLines}>
          {text}
        </Text>
      </View>
    </View>
  );
}

/** Long values ("80.7%", "414×") shrink so they fit the 80px circle on every platform. */
function valueSize(v: string): number {
  return v.length <= 4 ? 28 : v.length === 5 ? 23 : 19;
}

function statCaption(s: Stat): string {
  return [s.metric, s.change].filter(Boolean).join(' · ');
}

/** "MY BIGGEST FLEX" sticker: a big number in a circle next to the claim. */
export function StatSticker({ stat, text, numberOfLines = 3 }: { stat: Stat | null; text: string; numberOfLines?: number }) {
  const { c } = useTheme();
  const caption = stat ? statCaption(stat) : '';
  // Under the number: whatever the line beside it doesn't already say (no repeats).
  const change = stat?.change && !stat.change.startsWith('from ') ? stat.change : null;
  const sub = !stat ? null : stat.metric && !text.includes(stat.metric) ? stat.metric : change;
  return (
    <View
      style={[styles.sticker, { backgroundColor: c.chipBg }]}
      accessible
      accessibilityLabel={`My biggest flex${stat ? `: ${stat.value} ${caption}` : ''}. ${text}`}>
      {stat ? (
        <View style={[styles.circle, { backgroundColor: c.secondary }]}>
          <Text
            style={[styles.circleValue, { color: c.secondaryText, fontSize: valueSize(stat.value) }]}
            numberOfLines={1}
            adjustsFontSizeToFit>
            {stat.value}
          </Text>
          {sub ? (
            <Text style={[styles.circleMetric, { color: c.secondaryText }]} numberOfLines={1} adjustsFontSizeToFit>
              {sub}
            </Text>
          ) : null}
        </View>
      ) : (
        <View style={[styles.circle, { backgroundColor: c.secondary }]}>
          <Text style={[styles.circleValue, { color: c.secondaryText }]}>★</Text>
        </View>
      )}
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={[styles.sectionTitle, { color: c.secondary }]}>My biggest flex</Text>
        <Text style={[styles.stickerText, { color: c.text }]} numberOfLines={numberOfLines}>
          {text}
        </Text>
        {stat?.better ? (
          <Text style={[type.small, { color: c.textMuted }]}>
            {stat.change?.startsWith('from ') ? `Was ${stat.change.slice(5)} · ` : ''}
            {stat.better === 'lower' ? 'lower is better' : 'higher is better'}
          </Text>
        ) : null}
      </View>
    </View>
  );
}

export type FactRow = { icon: string; label: string; value: string; muted?: boolean };

/** Scannable label/value rows (Task, Method, Data, Beats...), a few words each. */
export function FactSheet({ rows }: { rows: FactRow[] }) {
  const { c } = useTheme();
  if (!rows.length) return null;
  return (
    <View style={[styles.factSheet, { borderColor: c.border }]}>
      {rows.map((r, i) => (
        <View
          key={r.label}
          style={[styles.factRow, i > 0 && { borderTopWidth: 1, borderTopColor: c.border }]}
          accessible
          accessibilityLabel={`${r.label}: ${r.value}`}>
          <Text style={styles.factIcon} importantForAccessibility="no">
            {r.icon}
          </Text>
          <Text style={[styles.factLabel, { color: c.textMuted }]}>{r.label}</Text>
          <Text style={[styles.factValue, { color: r.muted ? c.textMuted : c.text }]}>
            {r.value}
          </Text>
        </View>
      ))}
    </View>
  );
}

/** A row of number tiles, e.g. the stats in the flex sentence. */
export function StatTiles({ stats }: { stats: Stat[] }) {
  const { c } = useTheme();
  return (
    <View style={styles.tiles}>
      {stats.map((s, i) => (
        <View key={i} style={[styles.statTile, { backgroundColor: c.secondary }]}>
          <Text style={[styles.tileValue, { color: c.secondaryText }]} numberOfLines={1} adjustsFontSizeToFit>
            {s.value}
          </Text>
          <Text style={[type.small, { color: c.secondaryText }]} numberOfLines={1}>
            {statCaption(s) || 'reported'}
          </Text>
        </View>
      ))}
    </View>
  );
}

/** Compact "by the numbers" row for the swipe card. */
export function NumberRow({ numbers }: { numbers: Stat[] }) {
  const { c } = useTheme();
  if (!numbers.length) return null;
  return (
    <View style={{ gap: 6 }}>
      <Text style={[styles.sectionTitle, { color: c.textMuted }]}>By the numbers</Text>
      <View style={styles.tiles}>
        {numbers.map((n, i) => (
          <View
            key={i}
            style={[styles.numTile, { borderColor: c.border, backgroundColor: c.surface }]}
            accessible
            accessibilityLabel={`${n.value} ${numberCaption(n)}`}>
            <Text style={[styles.numValue, { color: c.secondary }]} numberOfLines={1} adjustsFontSizeToFit>
              {n.value}
            </Text>
            <Text style={[styles.numCaption, { color: c.textMuted }]} numberOfLines={1}>
              {numberCaption(n)}
            </Text>
          </View>
        ))}
      </View>
    </View>
  );
}

/** The flex as a highlighted quote when the paper reports no number. */
export function FlexQuote({ text, numberOfLines = 4, title = '★ My biggest flex' }: { text: string; numberOfLines?: number; title?: string }) {
  const { c } = useTheme();
  return (
    <View style={[styles.flexQuote, { backgroundColor: c.secondary }]} accessible accessibilityLabel={`${title}. ${text}`}>
      <Text style={[styles.sectionTitle, { color: c.secondaryText, opacity: 0.85 }]}>{title}</Text>
      <Text style={[styles.flexQuoteText, { color: c.secondaryText }]} numberOfLines={numberOfLines}>
        {text}
      </Text>
    </View>
  );
}

/** Four facts at a glance: born, citations, access, authors. */
export function VitalStats({ items }: { items: { value: string; label: string }[] }) {
  const { c } = useTheme();
  return (
    <View style={styles.vitals}>
      {items.map((it) => (
        <View
          key={it.label}
          style={[styles.vital, { backgroundColor: c.surface }]}
          accessible
          accessibilityLabel={`${it.label}: ${it.value}`}>
          <Text style={[styles.vitalValue, { color: c.text }]} numberOfLines={1} adjustsFontSizeToFit>
            {it.value}
          </Text>
          <Text style={[type.small, { color: c.textMuted }]}>{it.label}</Text>
        </View>
      ))}
    </View>
  );
}

/** Pill chip with an optional tick, in green / indigo / neutral. */
export function Pill({ label, tone = 'indigo', tick }: { label: string; tone?: 'green' | 'indigo' | 'red' | 'neutral'; tick?: boolean }) {
  const { c } = useTheme();
  const [bg, fg] = {
    green: [c.greenBg, c.green],
    indigo: [c.chipBg, c.chipText],
    red: [c.redBg, c.red],
    neutral: [c.surfaceMuted, c.textMuted],
  }[tone];
  return (
    <View style={[styles.pill, { backgroundColor: bg }]}>
      <Text style={[styles.pillText, { color: fg }]} numberOfLines={1}>
        {tick ? '✓ ' : ''}
        {label}
      </Text>
    </View>
  );
}

/** "Source: abstract" link that reveals the exact quotes behind a claim. */
export function SourceToggle({ claim, color }: { claim: Claim; color?: string }) {
  const { c } = useTheme();
  const [open, setOpen] = useState(false);
  const quotes = claim.evidence.filter((e) => e.quote.trim() && e.quote !== claim.text);
  if (!quotes.length) return null;
  const tint = color ?? c.secondary;
  return (
    <View style={{ gap: space.xs }}>
      <Pressable
        onPress={() => setOpen((o) => !o)}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        hitSlop={10}
        style={({ pressed }) => [styles.sourceBtn, pressed && { opacity: 0.6 }]}>
        <Text style={[type.small, { color: tint, fontFamily: font.semibold }]}>
          {open ? 'Hide source' : `Source: ${quotes[0].source.replace('_', ' ')}`}
        </Text>
      </Pressable>
      {open
        ? quotes.map((e, i) => (
            <Text
              key={i}
              style={[type.small, styles.quote, { color: c.textMuted, borderLeftColor: tint }]}
              accessibilityLabel={`Quote from the ${e.source}: ${e.quote}`}>
              “{e.quote}”
            </Text>
          ))
        : null}
    </View>
  );
}

const styles = StyleSheet.create({
  sectionTitle: { fontSize: 11, fontFamily: font.bold, letterSpacing: 0.9, textTransform: 'uppercase' },
  bubbleRow: { flexDirection: 'row', gap: 10, alignItems: 'flex-start' },
  avatar: { width: 28, height: 28, borderRadius: 14, marginTop: 2 },
  bubble: {
    flex: 1,
    borderTopLeftRadius: 4,
    borderTopRightRadius: 18,
    borderBottomLeftRadius: 18,
    borderBottomRightRadius: 18,
    paddingHorizontal: 14,
    paddingVertical: 10,
  },
  sticker: { flexDirection: 'row', alignItems: 'center', gap: 14, borderRadius: 18, paddingVertical: 12, paddingHorizontal: 14 },
  circle: { width: 80, height: 80, borderRadius: 40, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 6 },
  factSheet: { borderWidth: 1, borderRadius: 14, paddingHorizontal: 12 },
  factRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 8, paddingVertical: 8 },
  factIcon: { fontSize: 14, width: 20, textAlign: 'center', lineHeight: 19 },
  factLabel: { fontSize: 11, fontFamily: font.bold, width: 56, textTransform: 'uppercase', letterSpacing: 0.4, lineHeight: 19 },
  factValue: { flex: 1, fontSize: 14, lineHeight: 19, fontFamily: font.semibold },
  circleValue: { fontSize: 30, fontFamily: font.display, lineHeight: 34 },
  circleMetric: { fontSize: 11, fontFamily: font.bold, letterSpacing: 0.5 },
  stickerText: { fontSize: 15, fontFamily: font.semibold, lineHeight: 20 },
  tiles: { flexDirection: 'row', gap: space.sm },
  statTile: { flex: 1, maxWidth: 150, borderRadius: 16, paddingVertical: 12, paddingHorizontal: 8, alignItems: 'center' },
  tileValue: { fontSize: 26, fontFamily: font.display },
  vitals: { flexDirection: 'row', gap: space.sm },
  numTile: { flex: 1, maxWidth: 140, borderWidth: 1.5, borderRadius: 14, paddingVertical: 8, paddingHorizontal: 6, alignItems: 'center' },
  numValue: { fontSize: 20, fontFamily: font.display },
  numCaption: { fontSize: 11, fontFamily: font.semibold },
  flexQuote: { borderRadius: 18, padding: 16, gap: 6 },
  flexQuoteText: { fontSize: 16, lineHeight: 22, fontFamily: font.semibold },
  vital: { flex: 1, borderRadius: radius.md, paddingVertical: 10, paddingHorizontal: 4, alignItems: 'center', gap: 2 },
  vitalValue: { fontSize: 18, fontFamily: font.display },
  pill: { borderRadius: radius.pill, paddingHorizontal: 12, paddingVertical: 6, maxWidth: 260 },
  pillText: { fontSize: 13, fontFamily: font.semibold },
  sourceBtn: { alignSelf: 'flex-start', paddingVertical: 4 },
  quote: { fontStyle: 'italic', borderLeftWidth: 3, paddingLeft: space.sm },
});
