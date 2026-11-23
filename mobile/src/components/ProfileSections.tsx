/** The expanded profile: every personality field with provenance, plus real links. */
import { Linking, Pressable, StyleSheet, Text, View } from 'react-native';

import { authorLine, paperLink, type FamilyMember, type Paper } from '@/models/paper';
import { minTouch, radius, space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

import { Section } from './CardBody';
import { ClaimBlock } from './ClaimBlock';
import { PaperGraphic } from './PaperGraphic';
import { Badge, Banner, Chip } from './ui';

const VERIFICATION_COPY = {
  verified: 'Every claim below was checked against the abstract.',
  partially_verified: 'Some generated claims failed our evidence check and were removed.',
  metadata_only: 'No abstract available, so this profile only uses bibliographic metadata.',
} as const;

function LinkRow({ label, url, hint }: { label: string; url: string; hint?: string }) {
  const { c } = useTheme();
  return (
    <Pressable
      onPress={() => Linking.openURL(url)}
      accessibilityRole="link"
      accessibilityHint={hint ?? 'Opens in your browser'}
      style={({ pressed }) => [styles.link, { borderColor: c.border, opacity: pressed ? 0.7 : 1 }]}>
      <Text style={[type.body, { color: c.secondary, fontWeight: '700', flex: 1 }]} numberOfLines={2}>
        {label}
      </Text>
      <Text style={{ color: c.secondary }} accessible={false}>↗</Text>
    </Pressable>
  );
}

function FamilyList({ title, members }: { title: string; members: FamilyMember[] }) {
  const { c } = useTheme();
  if (!members.length) return null;
  return (
    <View style={{ gap: space.xs }}>
      <Text style={[type.small, { color: c.textMuted, fontWeight: '700' }]}>{title}</Text>
      {members.map((m) => (
        <LinkRow
          key={m.openalex_id}
          label={`${m.title}${m.year ? ` (${m.year})` : ''}`}
          url={m.url ?? `https://openalex.org/${m.openalex_id}`}
        />
      ))}
    </View>
  );
}

export function ProfileSections({ paper }: { paper: Paper }) {
  const { c } = useTheme();
  const p = paper.profile.personality;
  const meta = [paper.publication_year, paper.venue, `${paper.cited_by_count.toLocaleString()} citations`]
    .filter(Boolean)
    .join(' · ');
  return (
    <View style={{ gap: space.lg }}>
      <View style={[styles.hero, { backgroundColor: c.surface }]}>
        <PaperGraphic paper={paper} height={160} />
        <View style={{ padding: space.lg, gap: space.xs }}>
          <Text style={[type.title, { color: c.text }]} accessibilityRole="header">
            {paper.title}
          </Text>
          <Text style={[type.small, { color: c.textMuted }]}>{authorLine(paper, 6)}</Text>
          <Text style={[type.small, { color: c.textMuted }]}>{meta}</Text>
        </View>
      </View>

      {paper.is_mock ? <Banner>⚠️ Mock data for testing, not a real paper.</Banner> : null}

      {p ? (
        <>
          <Banner>
            {p.disclaimer} {VERIFICATION_COPY[p.verification_status]}
          </Banner>
          {p.interests.length ? (
            <Section title="My interests" emoji="✨">
              <View style={styles.chips}>
                {p.interests.map((t) => (
                  <Chip key={t} label={t} />
                ))}
              </View>
            </Section>
          ) : null}
          <Section title="About me" emoji="👋">
            <ClaimBlock claim={p.about_me} showEvidence />
          </Section>
          {p.biggest_flex ? (
            <Section title="My biggest flex" emoji="💪">
              <ClaimBlock claim={p.biggest_flex} showEvidence />
            </Section>
          ) : null}
          {paper.match ? (
            <Section title="We're a match if…" emoji="💘">
              <Text style={[type.body, { color: c.text }]}>{paper.match.text}</Text>
              <Badge label={`Keyword overlap · ${paper.match.strength}`} tone="neutral" />
            </Section>
          ) : null}
          <Section title="Looking for…" emoji="🔭">
            {p.looking_for.length ? (
              p.looking_for.map((cl, i) => <ClaimBlock key={i} claim={cl} showEvidence />)
            ) : (
              <Text style={[type.small, { color: c.textMuted }]}>
                I haven’t said what I’m looking for yet, and we won’t guess for you.
              </Text>
            )}
          </Section>
          <Section title="My green flags" emoji="🟢">
            {p.green_flags.length ? (
              p.green_flags.map((f, i) => <ClaimBlock key={i} claim={f} flag={f} showEvidence />)
            ) : (
              <Text style={[type.small, { color: c.textMuted }]}>No strengths could be verified from the abstract.</Text>
            )}
          </Section>
          <Section title="My red flags" emoji="🚩">
            {p.red_flags.length ? (
              p.red_flags.map((f, i) => <ClaimBlock key={i} claim={f} flag={f} showEvidence />)
            ) : (
              <Text style={[type.small, { color: c.textMuted }]}>
                My abstract doesn’t mention limitations. That doesn’t mean I have none, so check the full paper.
              </Text>
            )}
          </Section>
          <Section title="My family tree" emoji="🌳">
            {p.family_tree.status === 'available' ? (
              <>
                <FamilyList title="Built on (most-cited references)" members={p.family_tree.foundations} />
                <FamilyList title="Inspired (most-cited follow-ups)" members={p.family_tree.follow_ups} />
                <Text style={[type.tiny, { color: c.textMuted }]}>VERIFIED CITATIONS FROM OPENALEX</Text>
              </>
            ) : (
              <Text style={[type.small, { color: c.textMuted }]}>
                {p.family_tree.status === 'none_found'
                  ? 'OpenAlex lists no references or citations for me yet.'
                  : 'Family tree unavailable right now.'}
              </Text>
            )}
          </Section>
        </>
      ) : (
        <Banner>
          {paper.profile.status === 'pending' || paper.profile.status === 'running'
            ? 'This profile is still being written. Pull back later. Search results never wait for it.'
            : 'No personality profile is available for this paper.'}
        </Banner>
      )}

      {paper.abstract ? (
        <Section title="Abstract (source text)" emoji="📄">
          <Text style={[type.small, { color: c.text }]}>{paper.abstract}</Text>
        </Section>
      ) : null}

      <Section title="Meet me for real" emoji="🔗">
        <LinkRow label={paper.open_access_url ? 'Read the paper (open access)' : 'Read the paper'} url={paperLink(paper)} />
        <LinkRow label="OpenAlex record" url={paper.provenance.source_record_url} />
      </Section>

      {p ? (
        <Text style={[type.tiny, { color: c.textMuted }]} accessibilityLabel="Profile provenance">
          PROFILE {p.generator_version} · {p.provider}/{p.model} · PROMPT {p.prompt_version} ·{' '}
          {p.generated_at.slice(0, 10)}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  hero: { borderRadius: radius.lg, overflow: 'hidden' },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.xs },
  link: {
    minHeight: minTouch,
    borderWidth: 1,
    borderRadius: radius.md,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
  },
});
