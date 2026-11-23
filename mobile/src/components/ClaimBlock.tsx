/** Renders one grounded claim with an honest provenance label. */
import { StyleSheet, Text, View } from 'react-native';

import type { Claim, GreenFlag, RedFlag } from '@/models/paper';
import { space, type } from '@/theme/tokens';
import { useTheme } from '@/theme/useTheme';

import { Badge } from './ui';

export function basisLabel(claim: Claim): { label: string; tone: 'green' | 'hypothesis' | 'neutral' } {
  if (claim.basis === 'hypothesis') return { label: 'Hypothesis', tone: 'hypothesis' };
  if (claim.basis === 'metadata') return { label: 'From metadata', tone: 'neutral' };
  return { label: 'Quoted from abstract', tone: 'green' };
}

export function flagLabel(flag: GreenFlag | RedFlag): string {
  if ('kind' in flag) return flag.kind === 'architectural' ? 'Design' : 'Reported result';
  return flag.origin === 'author_reported' ? 'Author-reported' : 'AI-inferred';
}

export function ClaimBlock({
  claim,
  flag,
  showEvidence = false,
  numberOfLines,
}: {
  claim: Claim;
  flag?: GreenFlag | RedFlag;
  showEvidence?: boolean;
  numberOfLines?: number;
}) {
  const { c } = useTheme();
  const basis = basisLabel(claim);
  const flagTone = flag && ('kind' in flag ? 'green' : flag.origin === 'ai_inferred' ? 'hypothesis' : 'red');
  return (
    <View style={styles.wrap}>
      <Text style={[type.body, { color: c.text }]} numberOfLines={numberOfLines}>
        {claim.text}
      </Text>
      {showEvidence ? (
        <>
          <View style={styles.badges}>
            {flag && flagTone ? <Badge label={flagLabel(flag)} tone={flagTone} /> : null}
            <Badge label={basis.label} tone={basis.tone} />
          </View>
          {claim.evidence
            .filter((e) => e.quote !== claim.text)
            .map((e, i) => (
              <Text
                key={i}
                style={[type.small, styles.quote, { color: c.textMuted, borderLeftColor: c.border }]}
                accessibilityLabel={`Evidence from ${e.source}: ${e.quote}`}>
                “{e.quote}”
              </Text>
            ))}
        </>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: space.xs },
  badges: { flexDirection: 'row', gap: space.xs, flexWrap: 'wrap' },
  quote: { fontStyle: 'italic', borderLeftWidth: 3, paddingLeft: space.sm },
});
