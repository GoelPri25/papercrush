/** Static content of a swipe card (kept free of gesture/animation code so it is easy to test). */
import { StyleSheet, Text, View } from 'react-native';

import { authorLine, type Paper, type RecommendationKind } from '@/models/paper';
import { radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

import { ClaimBlock } from './ClaimBlock';
import { PaperGraphic } from './PaperGraphic';
import { Chip } from './ui';

export function Section({ title, emoji, children }: { title: string; emoji: string; children: React.ReactNode }) {
  const { c } = useTheme();
  return (
    <View style={styles.section}>
      <Text style={[type.heading, { color: c.secondary }]} accessibilityRole="header">
        {emoji} {title}
      </Text>
      {children}
    </View>
  );
}

const WHY_EMOJI: Record<RecommendationKind, string> = {
  looking_for: '🔭',
  similar_to_match: '💞',
  interest: '✨',
  impact: '📈',
  recent: '🆕',
  search_rank: '🔎',
};

export function CardBody({ paper }: { paper: Paper }) {
  const { c } = useTheme();
  const p = paper.profile.personality;
  const interests = p?.interests.length ? p.interests : paper.topics.slice(0, 5);
  return (
    <View style={[styles.card, { backgroundColor: c.surface }]}>
      <PaperGraphic paper={paper} height={120} />
      <View style={styles.body}>
        <Text style={[type.title, { color: c.text }]} numberOfLines={3}>
          {paper.title}
        </Text>
        <Text style={[type.small, { color: c.textMuted }]} numberOfLines={1}>
          {[paper.publication_year, authorLine(paper)].filter(Boolean).join(' · ')}
        </Text>
        {paper.why ? (
          <View
            style={[styles.why, { backgroundColor: c.chipBg }]}
            accessible
            accessibilityLabel={`Why you're seeing this: ${paper.why.text}`}
          >
            <Text style={[type.small, { color: c.chipText }]} numberOfLines={2}>
              {WHY_EMOJI[paper.why.kind]} {paper.why.text}
            </Text>
          </View>
        ) : null}
        {interests.length ? (
          <View style={styles.chips} accessibilityLabel={`Interests: ${interests.join(', ')}`}>
            {interests.slice(0, 3).map((t) => (
              <Chip key={t} label={t} />
            ))}
          </View>
        ) : null}
        {p ? (
          <>
            <Section title="About me" emoji="👋">
              <ClaimBlock claim={p.about_me} numberOfLines={3} />
            </Section>
            {p.biggest_flex ? (
              <Section title="My biggest flex" emoji="💪">
                <ClaimBlock claim={p.biggest_flex} numberOfLines={3} />
              </Section>
            ) : null}
          </>
        ) : (
          <Text style={[type.small, { color: c.textMuted }]}>
            {paper.profile.status === 'pending' || paper.profile.status === 'running'
              ? 'My profile is still being written. Tap to read my abstract.'
              : 'No profile yet. Tap to read my details.'}
          </Text>
        )}
        {paper.match ? (
          <Section title="We're a match if…" emoji="💘">
            <Text style={[type.small, { color: c.text }]} numberOfLines={3}>
              {paper.match.text}
            </Text>
          </Section>
        ) : null}
        {p?.source_coverage !== 'full_text' ? (
          <Text style={[type.tiny, { color: c.textMuted }]}>
            {p?.source_coverage === 'metadata_only' ? 'NO ABSTRACT · METADATA ONLY' : 'BASED ON ABSTRACT ONLY'}
          </Text>
        ) : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  why: { borderRadius: radius.md, paddingHorizontal: space.sm, paddingVertical: space.xs },
  card: { flex: 1, borderRadius: radius.lg, overflow: 'hidden' },
  body: { padding: space.lg, gap: space.sm, flex: 1 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.xs },
  section: { gap: 2 },
});
