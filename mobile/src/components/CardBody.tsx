/**
 * Static content of a swipe card (kept free of gesture/animation code so it is easy to test).
 * Scannable, not sentences: cover -> title (citations on the side) -> TL;DR -> biggest flex
 * (number + what/where it measures, never the number twice) -> fact sheet (task, method,
 * data, beats, code: a few words each) -> strength chips -> "we're a match if".
 * Numbers are copied from the abstract; fact-sheet items were verified on the server
 * against verbatim abstract quotes. Until the fact sheet arrives, the card falls back to
 * the grounded profile sentences.
 */
import { ScrollView, StyleSheet, Text, View } from 'react-native';

import { compactCount, paperNumbers, pickHeadline, stickerLine, tidyClaim } from '@/lib/stats';
import { abstractOf, authorLine, type Paper, type PaperFacts, type RecommendationKind } from '@/models/paper';
import { font, radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

import { Bubble, type FactRow, FactSheet, FlexQuote, NumberRow, Pill, Section, StatSticker } from './cardParts';
import { accentFor, PaperGraphic } from './PaperGraphic';

export { Section };

const WHY_PREFIX: Record<RecommendationKind, string> = {
  looking_for: 'Fits your search',
  similar_to_match: 'Like a match',
  interest: 'Your interests',
  impact: 'Highly cited',
  recent: 'New',
  search_rank: 'Top result',
};

function factRows(f: PaperFacts | null | undefined): FactRow[] {
  if (!f) return [];
  const list = (xs: { value: string }[]) => xs.map((x) => x.value).join(', ');
  const rows: (FactRow | null)[] = [
    f.task ? { icon: '🎯', label: 'Task', value: f.task.value } : null,
    f.method ? { icon: '🛠', label: 'Method', value: f.method.value } : null,
    f.data.length ? { icon: '📊', label: 'Data', value: list(f.data) } : null,
    f.beats.length ? { icon: '🏆', label: 'Beats', value: list(f.beats) } : null,
    f.also ? { icon: '⚡', label: 'Also', value: f.also.value } : null,
    f.code ? { icon: '🔓', label: 'Code', value: 'Released' } : null,
  ];
  return rows.filter((r): r is FactRow => !!r);
}

export function CardBody({ paper }: { paper: Paper }) {
  const { c } = useTheme();
  const p = paper.profile.personality;
  const accent = accentFor(paper);
  const interests = p?.interests.length ? p.interests : paper.topics.slice(0, 5);
  const flex = p?.biggest_flex ?? null;
  const experiments = (p?.green_flags ?? []).filter((g) => g.kind === 'experimental').map((g) => g.text);
  // Numbers from the flex first, then reported results, then the whole abstract.
  const abstract = abstractOf(paper);
  const numbers = paperNumbers([flex?.text, ...experiments, abstract?.text], 5);
  const headline = pickHeadline(numbers);
  const facts = p?.facts_status === 'ready' ? p.facts : null;
  const factsComing = p?.facts_status === 'pending' || p?.facts_status === 'running';
  // "Also" often restates the flex number; skip it then.
  const rows = factRows(facts).filter(
    (r) => !(r.label === 'Also' && headline && facts?.also?.quote.includes(headline.value)),
  );
  const others = numbers.filter((n) => n !== headline).slice(0, 3);
  const greens = p?.green_flags.length ?? 0;
  const reds = p?.red_flags.length ?? 0;
  const strengths = facts?.strengths.map((s) => s.value) ?? [];
  // The flex line says what the number measures and where; never the number again.
  const stickerText = headline ? stickerLine(headline, facts?.data[0]?.value) : null;
  const flexText = !headline && !facts && flex ? tidyClaim(flex.text) : null;

  return (
    <View style={[styles.card, { backgroundColor: c.surface }]}>
      {/* Scrolls vertically (the swipe only takes horizontal drags), so nothing is cut off. */}
      <ScrollView
        style={{ flex: 1 }}
        contentContainerStyle={{ flexGrow: 1 }}
        showsVerticalScrollIndicator
        nestedScrollEnabled>
        <PaperGraphic paper={paper} height={88} />
        <View style={styles.body}>
          <View style={{ gap: 4 }}>
            <Text style={[styles.title, { color: c.text }]}>{paper.title}</Text>
            <View style={styles.metaRow}>
              <Text style={[type.small, { color: c.textMuted, flex: 1 }]} numberOfLines={1}>
                {authorLine(paper, 2)}
              </Text>
              <Text style={[styles.side, { color: c.textMuted }]}>{compactCount(paper.cited_by_count)} cites</Text>
            </View>
          </View>

          {headline && stickerText ? (
            <StatSticker stat={headline} text={stickerText} />
          ) : flexText ? (
            <FlexQuote text={flexText} numberOfLines={0} />
          ) : null}

          {facts?.tldr ? (
            <Text style={[styles.tldr, { color: c.text }]}>
              <Text style={{ color: c.secondary, fontFamily: font.bold }}>TL;DR </Text>
              {facts.tldr.value}
            </Text>
          ) : null}

          <FactSheet rows={rows} />
          {facts ? null : <NumberRow numbers={others} />}

          {facts ? null : factsComing ? (
            <Text style={[type.small, { color: c.textMuted }]}>✍️ Writing my fact sheet… it appears here in a few seconds.</Text>
          ) : p && !headline && !flexText ? (
            <Bubble text={tidyClaim(p.about_me.text)} accent={accent} muted />
          ) : !p ? (
            <Text style={[type.small, { color: c.textMuted }]}>
              {paper.profile.status === 'pending' || paper.profile.status === 'running'
                ? 'My profile is still being written. Tap to read my abstract.'
                : 'No profile yet. Tap to read my details.'}
            </Text>
          ) : null}

          {strengths.length || greens || reds || interests.length ? (
            <View style={styles.chips} accessibilityLabel={`Strengths: ${strengths.join(', ')}. Interests: ${interests.join(', ')}`}>
              {strengths.map((s) => (
                <Pill key={s} tone="green" tick label={s} />
              ))}
              {!strengths.length && greens ? <Pill tone="green" tick label={`${greens} green flag${greens > 1 ? 's' : ''}`} /> : null}
              {reds ? <Pill tone="red" label={`${reds} red flag${reds > 1 ? 's' : ''}`} /> : null}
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
            {p?.source_coverage !== 'full_text' ? (
              <Text style={[type.tiny, { color: c.textMuted }]}>
                {p?.source_coverage === 'metadata_only'
                  ? 'NO ABSTRACT · METADATA ONLY'
                  : abstract?.source === 'pdf'
                    ? 'ABSTRACT READ FROM THE PDF'
                    : abstract?.source === 'semantic_scholar'
                      ? 'ABSTRACT VIA SEMANTIC SCHOLAR'
                      : 'BASED ON ABSTRACT ONLY'}{' '}
                · TAP FOR FULL PROFILE
              </Text>
            ) : null}
          </View>
        </View>
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { flex: 1, borderRadius: radius.lg, overflow: 'hidden' },
  body: { paddingHorizontal: space.lg, paddingTop: space.md, paddingBottom: space.md, gap: space.md, flex: 1 },
  title: { fontSize: 21, fontFamily: font.display, lineHeight: 26 },
  tldr: { fontSize: 15, lineHeight: 20, fontFamily: font.medium },
  metaRow: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  side: { fontSize: 12, fontFamily: font.semibold },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  footer: { marginTop: 'auto', borderTopWidth: 1, paddingTop: space.sm, gap: 6 },
});
