/**
 * The expanded profile: vital stats, about me, biggest flex (number tiles), green and red
 * flags, hunches, family tree and real links. Every claim keeps an honest provenance badge,
 * and its exact abstract quote is one tap away ("Source: abstract").
 */
import { useState } from "react";
import { Linking, Pressable, StyleSheet, Text, View } from "react-native";

import { compactCount, paperNumbers, tidyClaim } from "@/lib/stats";
import {
  ABSTRACT_SOURCE_LABEL,
  abstractOf,
  authorLine,
  paperLink,
  pdfLink,
  type Claim,
  type Fact,
  type FamilyMember,
  type GreenFlag,
  type Paper,
  type RedFlag,
} from "@/models/paper";
import { font, minTouch, radius, space, type } from "@/theme/tokens";
import { useTheme } from "@/theme/useTheme";

import {
  Bubble,
  Section,
  SourceToggle,
  StatTiles,
  VitalStats,
} from "./cardParts";
import { basisLabel, flagLabel } from "./ClaimBlock";
import { accentFor, PaperGraphic } from "./PaperGraphic";
import { Badge, Banner, Chip } from "./ui";

const VERIFICATION_COPY = {
  verified: "",
  partially_verified:
    "Some generated claims failed our evidence check and were removed.",
  metadata_only:
    "No abstract available, so this profile only uses bibliographic metadata.",
} as const;

function LinkRow({
  label,
  url,
  trailing,
  hint,
}: {
  label: string;
  url: string;
  trailing?: string;
  hint?: string;
}) {
  const { c } = useTheme();
  return (
    <Pressable
      onPress={() => Linking.openURL(url)}
      accessibilityRole="link"
      accessibilityHint={hint ?? "Opens in your browser"}
      style={({ pressed }) => [
        styles.link,
        { backgroundColor: c.surface, opacity: pressed ? 0.7 : 1 },
      ]}
    >
      <Text style={[type.small, { color: c.text, flex: 1 }]} numberOfLines={2}>
        {label}
      </Text>
      {trailing ? (
        <Text
          style={[
            type.small,
            { color: c.textMuted, fontFamily: font.semibold },
          ]}
        >
          {trailing}
        </Text>
      ) : null}
    </Pressable>
  );
}

function FamilyList({
  title,
  members,
}: {
  title: string;
  members: FamilyMember[];
}) {
  const { c } = useTheme();
  if (!members.length) return null;
  return (
    <View style={{ gap: 6 }}>
      <Text
        style={[type.small, { color: c.textMuted, fontFamily: font.semibold }]}
      >
        {title}
      </Text>
      {members.map((m) => (
        <LinkRow
          key={m.openalex_id}
          label={`${m.title}${m.year ? ` (${m.year})` : ""}`}
          url={m.url ?? `https://openalex.org/${m.openalex_id}`}
          trailing={
            m.cited_by_count ? compactCount(m.cited_by_count) : undefined
          }
        />
      ))}
    </View>
  );
}

function Badges({ claim, flag }: { claim: Claim; flag?: GreenFlag | RedFlag }) {
  const basis = basisLabel(claim);
  const flagTone =
    flag &&
    ("kind" in flag
      ? "green"
      : flag.origin === "ai_inferred"
        ? "hypothesis"
        : "red");
  return (
    <View style={styles.badges}>
      {flag && flagTone ? (
        <Badge label={flagLabel(flag)} tone={flagTone} />
      ) : null}
      <Badge label={basis.label} tone={basis.tone} />
    </View>
  );
}

function FlagCard({
  flag,
  tone,
}: {
  flag: GreenFlag | RedFlag;
  tone: "green" | "red";
}) {
  const { c } = useTheme();
  const green = tone === "green";
  return (
    <View
      style={[
        styles.flag,
        green
          ? { backgroundColor: c.greenBg }
          : {
              backgroundColor: c.surface,
              borderColor: c.redBg,
              borderWidth: 1.5,
            },
      ]}
    >
      <Badges claim={flag} flag={flag} />
      <Text style={[type.body, { color: c.text }]}>{tidyClaim(flag.text)}</Text>
      <SourceToggle claim={flag} color={green ? c.green : c.red} />
    </View>
  );
}

/** An AI-written flag from the fact sheet, with its abstract quote one tap away. */
function FactFlag({ fact, tone }: { fact: Fact; tone: "green" | "red" }) {
  const { c } = useTheme();
  const [open, setOpen] = useState(false);
  const green = tone === "green";
  const tint = green ? c.green : c.red;
  return (
    <View
      style={[
        styles.flag,
        green
          ? { backgroundColor: c.greenBg }
          : {
              backgroundColor: c.surface,
              borderColor: c.redBg,
              borderWidth: 1.5,
            },
      ]}
    >
      <Text style={[type.body, { color: c.text }]}>{fact.value}</Text>
      <Pressable
        onPress={() => setOpen((o) => !o)}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        hitSlop={10}
        style={{ alignSelf: "flex-start" }}
      >
        <Text style={[type.small, { color: tint, fontFamily: font.semibold }]}>
          {open ? "Hide source" : "Source: abstract"}
        </Text>
      </Pressable>
      {open ? (
        <Text
          style={[
            type.small,
            styles.quote,
            { color: c.textMuted, borderLeftColor: tint },
          ]}
          accessibilityLabel={`Quote from the abstract: ${fact.quote}`}
        >
          “{fact.quote}”
        </Text>
      ) : null}
    </View>
  );
}

function Hunch({ claim }: { claim: Claim }) {
  const { c } = useTheme();
  const hypothesis = claim.basis === "hypothesis";
  return (
    <View
      style={[
        styles.hunch,
        hypothesis
          ? {
              borderColor: c.hypothesis,
              backgroundColor: c.hypothesisBg,
              borderStyle: "dashed",
            }
          : { borderColor: c.border, backgroundColor: c.surface },
      ]}
    >
      <Badges claim={claim} />
      {hypothesis ? (
        <Text style={[type.tiny, { color: c.hypothesis }]}>
          A HUNCH · NOT TESTED IN MY ABSTRACT
        </Text>
      ) : null}
      <Text style={[type.body, { color: c.text }]}>
        {tidyClaim(claim.text)}
      </Text>
      <SourceToggle claim={claim} />
    </View>
  );
}

export function ProfileSections({ paper }: { paper: Paper }) {
  const { c } = useTheme();
  const [abstractOpen, setAbstractOpen] = useState(true);
  const p = paper.profile.personality;
  const accent = accentFor(paper);
  const abstract = abstractOf(paper);
  const flexStats = paperNumbers([p?.biggest_flex?.text, abstract?.text], 3);
  // The fact sheet's AI-written flags (with quotes) replace the keyword-picked ones once written.
  const facts = p?.facts_status === "ready" ? p.facts : null;
  const aiGreens = facts?.green_flags ?? [];
  const aiReds = facts?.red_flags ?? [];

  const abstractSection = abstract ? (
    <Section title="My abstract">
      {abstract.source !== "openalex" ? (
        <Text style={[type.tiny, { color: c.textMuted }]}>
          OpenAlex has no abstract for me, so this one was read from{" "}
          {ABSTRACT_SOURCE_LABEL[abstract.source]}.
        </Text>
      ) : null}
      <Text
        style={[type.small, { color: c.text }]}
        numberOfLines={abstractOpen ? undefined : 4}
      >
        {abstract.text}
      </Text>
      <Pressable
        onPress={() => setAbstractOpen((o) => !o)}
        accessibilityRole="button"
        accessibilityState={{ expanded: abstractOpen }}
        hitSlop={10}
        style={{ alignSelf: "flex-start" }}
      >
        <Text
          style={[
            type.small,
            { color: c.secondary, fontFamily: font.semibold },
          ]}
        >
          {abstractOpen ? "Show less" : "Read the whole abstract"}
        </Text>
      </Pressable>
    </Section>
  ) : null;

  return (
    <View style={{ gap: space.xl }}>
      <View style={[styles.hero, { backgroundColor: c.surface }]}>
        <PaperGraphic paper={paper} height={150} />
        <View style={{ padding: space.lg, gap: 6 }}>
          <Text
            style={[styles.title, { color: c.text }]}
            accessibilityRole="header"
          >
            {paper.title}
          </Text>
          <Text style={[type.small, { color: c.textMuted }]}>
            {authorLine(paper, 6)}
          </Text>
        </View>
      </View>

      <VitalStats
        items={[
          {
            value: paper.publication_year
              ? String(paper.publication_year)
              : "—",
            label: "born",
          },
          { value: compactCount(paper.cited_by_count), label: "citations" },
          { value: paper.is_open_access ? "Open" : "Closed", label: "access" },
          { value: String(paper.authors.length || "—"), label: "authors" },
        ]}
      />

      {paper.is_mock ? (
        <Banner>⚠️ Mock data for testing, not a real paper.</Banner>
      ) : null}

      {p ? (
        <>
          <Banner>
            {p.disclaimer} {VERIFICATION_COPY[p.verification_status]}
          </Banner>

          <Section title="About me">
            <Bubble text={tidyClaim(p.about_me.text)} accent={accent} />
            <View style={{ marginLeft: 38 }}>
              <SourceToggle claim={p.about_me} />
            </View>
          </Section>

          {p.biggest_flex ? (
            <Section title="My biggest flex">
              {flexStats.length ? <StatTiles stats={flexStats} /> : null}
              <Text style={[type.body, { color: c.text }]}>
                {tidyClaim(p.biggest_flex.text)}
              </Text>
              <SourceToggle claim={p.biggest_flex} />
            </Section>
          ) : null}

          {paper.match ? (
            <Section title="We're a match if…" color={c.primary}>
              <View style={[styles.matchBox, { backgroundColor: c.surface }]}>
                <Text style={[type.body, { color: c.text }]}>
                  {paper.match.text}
                </Text>
                <Badge
                  label={`Keyword overlap · ${paper.match.strength}`}
                  tone="neutral"
                />
              </View>
            </Section>
          ) : null}

          {aiGreens.length || p.green_flags.length ? (
            <Section title="My green flags" color={c.green}>
              {aiGreens.length
                ? aiGreens.map((f, i) => (
                    <FactFlag key={i} fact={f} tone="green" />
                  ))
                : p.green_flags.map((f, i) => (
                    <FlagCard key={i} flag={f} tone="green" />
                  ))}
            </Section>
          ) : null}

          {aiReds.length || p.red_flags.length ? (
            <Section title="My red flags" color={c.red}>
              {aiReds.length
                ? aiReds.map((f, i) => <FactFlag key={i} fact={f} tone="red" />)
                : p.red_flags.map((f, i) => (
                    <FlagCard key={i} flag={f} tone="red" />
                  ))}
            </Section>
          ) : null}

          {abstractSection}

          <Section title="Looking for…">
            {p.looking_for.length ? (
              p.looking_for.map((cl, i) => <Hunch key={i} claim={cl} />)
            ) : (
              <Text style={[type.small, { color: c.textMuted }]}>
                I haven’t said what I’m looking for yet, and we won’t guess for
                you.
              </Text>
            )}
          </Section>

          {p.interests.length ? (
            <Section title="My interests">
              <View style={styles.chips}>
                {p.interests.map((t) => (
                  <Chip key={t} label={t} />
                ))}
              </View>
            </Section>
          ) : null}

          <Section title="My family tree">
            {p.family_tree.status === "available" ? (
              <>
                <FamilyList
                  title="Built on"
                  members={p.family_tree.foundations}
                />
                {p.family_tree.foundations.length &&
                p.family_tree.follow_ups.length ? (
                  <View
                    style={styles.me}
                    accessible={false}
                    importantForAccessibility="no-hide-descendants"
                  >
                    <View
                      style={[styles.stem, { backgroundColor: c.border }]}
                    />
                    <View style={[styles.mePill, { backgroundColor: accent }]}>
                      <Text style={styles.meText}>ME</Text>
                    </View>
                    <View
                      style={[styles.stem, { backgroundColor: c.border }]}
                    />
                  </View>
                ) : null}
                <FamilyList
                  title="Inspired"
                  members={p.family_tree.follow_ups}
                />
                <Text style={[type.tiny, { color: c.textMuted }]}>
                  VERIFIED CITATIONS FROM OPENALEX
                </Text>
              </>
            ) : (
              <Text style={[type.small, { color: c.textMuted }]}>
                {p.family_tree.status === "none_found"
                  ? "OpenAlex lists no references or citations for me yet."
                  : paper.profile.status === "pending" ||
                      paper.profile.status === "running"
                    ? "Looking up my family tree on OpenAlex…"
                    : "Family tree unavailable right now."}
              </Text>
            )}
          </Section>
        </>
      ) : (
        <Banner>
          {paper.profile.status === "pending" ||
          paper.profile.status === "running"
            ? "My profile is still being written. Here’s my abstract in the meantime."
            : "No personality profile is available for this paper."}
        </Banner>
      )}
      {/* Without a profile yet, the abstract still gives something to read. */}
      {!p ? abstractSection : null}

      <Section title="Meet me for real">
        <LinkRow
          label={
            paper.open_access_url
              ? "Read the paper (open access) ↗"
              : "Read the paper ↗"
          }
          url={paperLink(paper)}
        />
        {pdfLink(paper) ? (
          <LinkRow
            label="Download the PDF ↓"
            url={pdfLink(paper)!}
            hint="Saves the PDF to your downloads"
          />
        ) : null}
        <LinkRow
          label="OpenAlex record"
          url={paper.provenance.source_record_url}
          trailing="↗"
        />
      </Section>

      {p ? (
        <Text
          style={[type.tiny, { color: c.textMuted }]}
          accessibilityLabel="Profile provenance"
        >
          PROFILE {p.generator_version} · {p.provider}/{p.model} · PROMPT{" "}
          {p.prompt_version} · {p.generated_at.slice(0, 10)}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  hero: { borderRadius: radius.lg, overflow: "hidden" },
  title: { fontSize: 24, fontFamily: font.display, lineHeight: 29 },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: space.xs },
  badges: { flexDirection: "row", gap: space.xs, flexWrap: "wrap" },
  flag: { borderRadius: 16, padding: 14, gap: 6 },
  quote: { borderLeftWidth: 3, paddingLeft: space.sm, fontStyle: "italic" },
  hunch: { borderRadius: 16, padding: 12, gap: 4, borderWidth: 1.5 },
  matchBox: { borderRadius: 16, padding: 14, gap: 8 },
  link: {
    minHeight: minTouch,
    borderRadius: radius.md,
    paddingHorizontal: space.md,
    paddingVertical: space.sm,
    flexDirection: "row",
    alignItems: "center",
    gap: space.sm,
  },
  me: { alignItems: "center", gap: 4 },
  stem: { width: 2, height: 12 },
  mePill: { borderRadius: 999, paddingHorizontal: 14, paddingVertical: 5 },
  meText: {
    color: "#FFFFFF",
    fontFamily: font.bold,
    fontSize: 12,
    letterSpacing: 0.6,
  },
});
