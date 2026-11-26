/**
 * Static content of a swipe card (kept free of gesture/animation code so it is easy to test).
 * Every card has the same sections in the same order, whatever the paper gave us:
 * cover -> title -> biggest flex (number sticker, else the claim, else "none reported") ->
 * TL;DR -> fact sheet (always Task, Method, Data, Beats, Code; "Writing…" while the AI is
 * on it, "Not in abstract" when it isn't stated) -> chips -> "we're a match if".
 * Numbers are copied from the abstract; fact-sheet items were verified on the server
 * against verbatim abstract quotes. Until the fact sheet arrives, the card falls back to
 * the grounded profile sentences.
 */
import { ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { cardFlex } from '@/lib/flex';
import { compactCount, tidyClaim } from '@/lib/stats';
import { authorLine, type Paper, type PaperFacts, type RecommendationKind } from '@/models/paper';
import { font, radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

import { type FactRow, FactSheet, Pill, Section, StatSticker } from './cardParts';
import { PaperGraphic } from './PaperGraphic';

export { Section };

const WHY_PREFIX: Record<RecommendationKind, string> = {
  looking_for: 'Fits your search',
  similar_to_match: 'Like a match',
  interest: 'Your interests',
  impact: 'Highly cited',
  recent: 'New',
  search_rank: 'Top result',
};

const FACT_LABELS = [
  ['🎯', 'Task'],
  ['🛠', 'Method'],
  ['📊', 'Data'],
  ['🏆', 'Beats'],
  ['🔓', 'Code'],
] as const;

/** Only what the fact sheet actually says; no fact sheet (yet), no rows. */
export function factRows(f: PaperFacts | null | undefined): FactRow[] {
  if (!f) return [];
  const list = (xs: { value: string }[]) => xs.map((x) => x.value).join(', ');
  const values: Record<(typeof FACT_LABELS)[number][1], string | null> = {
    Task: f.task?.value ?? null,
    Method: f.method?.value ?? null,
    Data: f.data.length ? list(f.data) : null,
    Beats: f.beats.length ? list(f.beats) : null,
    Code: f.code ? 'Released' : null,
  };
  return FACT_LABELS.flatMap(([icon, label]): FactRow[] => (values[label] ? [{ icon, label, value: values[label] }] : []));
}

export function CardBody({ paper }: { paper: Paper }) {
  const { c } = useTheme();
  // Phones: a shorter cover and tighter type so the card's content fits without scrolling.
  const compact = useWindowDimensions().height < 820;
  const p = paper.profile.personality;
  const interests = p?.interests.length ? p.interests : paper.topics.slice(0, 5);
  const { stat: headline, text: flexText } = cardFlex(paper);
  const facts = p?.facts_status === 'ready' ? p.facts : null;
  // Fact sheets fill in when ready; a card without one simply shows what it has.
  const rows = factRows(facts);
  const strengths = facts?.strengths.map((s) => s.value) ?? [];
  const tldr = facts?.tldr?.value ?? (p ? tidyClaim(p.about_me.text) : null);

  return (
    <View style={[styles.card, { backgroundColor: c.surface }]}>
      {/* Scrolls vertically (the swipe only takes horizontal drags), so nothing is cut off. */}
      <ScrollView
        style={{ flex: 1 }}
        contentContainerStyle={{ flexGrow: 1 }}
        showsVerticalScrollIndicator
        nestedScrollEnabled>
        <PaperGraphic paper={paper} height={compact ? 52 : 88} />
        <View style={[styles.body, compact && styles.bodyCompact]}>
          <View style={{ gap: 4 }}>
            <Text style={[styles.title, compact && styles.titleCompact, { color: c.text }]} numberOfLines={3}>
              {paper.title}
            </Text>
            <View style={styles.metaRow}>
              <Text style={[type.small, { color: c.textMuted, flex: 1 }]} numberOfLines={1}>
                {authorLine(paper, 2)}
              </Text>
              <Text style={[styles.side, { color: c.textMuted }]}>{compactCount(paper.cited_by_count)} cites</Text>
            </View>
          </View>

          {flexText ? <StatSticker stat={headline} text={flexText} numberOfLines={headline ? 3 : 0} /> : null}

          {tldr ? (
            <Text style={[styles.tldr, compact && styles.tldrCompact, { color: c.text }]}>
              <Text style={{ color: c.secondary, fontFamily: font.bold }}>TL;DR </Text>
              {tldr}
            </Text>
          ) : null}

          <FactSheet rows={rows} />

          {strengths.length || interests.length ? (
            <View style={styles.chips} accessibilityLabel={`Strengths: ${strengths.join(', ')}. Interests: ${interests.join(', ')}`}>
              {strengths.map((s) => (
                <Pill key={s} tone="green" tick label={s} />
              ))}
              {interests.slice(0, strengths.length ? 1 : 2).map((t) => (
                <Pill key={t} label={t} />
              ))}
            </View>
          ) : null}

          <View style={[styles.footer, { borderTopColor: c.border }]}>
            {paper.why ? (
              <Text style={[type.small, { color: c.textMuted }]} accessibilityLabel={`Why you're seeing this: ${paper.why.text}`}>
                <Text style={{ color: c.secondary, fontFamily: font.bold }}>{WHY_PREFIX[paper.why.kind]} · </Text>
                {paper.why.text}
              </Text>
            ) : null}
            {paper.match ? (
              <Text style={[type.small, { color: c.text }]}>
                <Text style={{ color: c.primary, fontFamily: font.bold }}>♥ We’re a match if… </Text>
                {paper.match.text}
              </Text>
            ) : null}
            <Text style={[type.tiny, { color: c.textMuted }]}>TAP FOR FULL PROFILE</Text>
          </View>
        </View>
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { flex: 1, borderRadius: radius.lg, overflow: 'hidden' },
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: space.md, gap: space.md, flex: 1 },
  bodyCompact: { paddingHorizontal: space.md, paddingTop: space.sm, gap: space.sm },
  title: { fontSize: 21, fontFamily: font.display, lineHeight: 26 },
  titleCompact: { fontSize: 18, lineHeight: 22 },
  tldrCompact: { fontSize: 14, lineHeight: 19 },
  tldr: { fontSize: 15, lineHeight: 20, fontFamily: font.medium },
  metaRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  side: { fontSize: 12, fontFamily: font.semibold },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  footer: { marginTop: 'auto', borderTopWidth: 1, paddingTop: space.sm, gap: 6 },
});
