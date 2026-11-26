/**
 * Typed mirrors of the backend API (backend/src/papercrush/schemas.py and
 * profiles/schema.py). Personality schema_version "2".
 */
export type EvidenceSource = 'abstract' | 'metadata' | 'full_text';
export type ClaimBasis = 'verified_quote' | 'metadata' | 'hypothesis';
export type SourceCoverage = 'full_text' | 'abstract_only' | 'metadata_only';
export type VerificationStatus = 'verified' | 'partially_verified' | 'metadata_only';
export type ProfileStatus =
  | 'not_requested'
  | 'pending'
  | 'running'
  | 'ready'
  | 'insufficient_source'
  | 'failed'
  | 'superseded';

export interface Evidence {
  source: EvidenceSource;
  quote: string;
}

export interface Claim {
  text: string;
  fact?: string | null;
  basis: ClaimBasis;
  evidence: Evidence[];
}

export interface GreenFlag extends Claim {
  kind: 'architectural' | 'experimental';
}

export interface RedFlag extends Claim {
  origin: 'author_reported' | 'ai_inferred';
}

export interface FamilyMember {
  openalex_id: string;
  title: string;
  year: number | null;
  url: string | null;
  cited_by_count: number;
}

export interface FamilyTree {
  status: 'available' | 'none_found' | 'unavailable';
  source: string;
  foundations: FamilyMember[];
  follow_ups: FamilyMember[];
}

/** One short card fact and the verbatim abstract quote behind it. */
export interface Fact {
  value: string;
  quote: string;
}

/** LLM-compressed fact sheet; every item verified against the abstract on the server. */
export interface PaperFacts {
  version: string;
  tldr?: Fact | null;
  task?: Fact | null;
  method?: Fact | null;
  data: Fact[];
  beats: Fact[];
  also?: Fact | null;
  code?: Fact | null;
  strengths: Fact[];
  /** facts-v3+: the paper's own strengths / limitations, each with a verbatim abstract quote. */
  green_flags?: Fact[];
  red_flags?: Fact[];
  /** The main measured result (facts-v2+): number and metric verified in a verbatim quote. */
  headline?: {
    number: string;
    metric: string;
    context?: string | null;
    better?: 'higher' | 'lower' | null;
    was?: string | null;
    quote: string;
  } | null;
}

export type FactsStatus = 'disabled' | 'pending' | 'running' | 'ready' | 'unavailable';

export interface PaperPersonality {
  schema_version: string;
  paper_id: string;
  generator_version: string;
  prompt_version: string;
  provider: string;
  model: string;
  generated_at: string;
  source_coverage: SourceCoverage;
  verification_status: VerificationStatus;
  disclaimer: string;
  about_me: Claim;
  biggest_flex: Claim | null;
  interests: string[];
  looking_for: Claim[];
  green_flags: GreenFlag[];
  red_flags: RedFlag[];
  family_tree: FamilyTree;
  facts?: PaperFacts | null;
  facts_status?: FactsStatus;
  /** Where the abstract came from; set when OpenAlex had none and it was recovered. */
  abstract_source?: AbstractSource;
  recovered_abstract?: string | null;
  abstract_url?: string | null;
}

export type AbstractSource = 'openalex' | 'semantic_scholar' | 'pdf';

export interface ProfileOut {
  status: ProfileStatus;
  generator_version: string;
  source_basis?: string | null;
  provider?: string | null;
  model?: string | null;
  generated_at?: string | null;
  personality: PaperPersonality | null;
}

export interface MatchExplanation {
  text: string;
  matched_terms: string[];
  evidence: Evidence[];
  method: string;
  strength: 'strong' | 'partial' | 'weak' | string;
}

export interface Author {
  name: string;
  orcid?: string | null;
}

export interface Paper {
  id: string;
  openalex_id: string;
  doi: string | null;
  title: string;
  authors: Author[];
  publication_year: number | null;
  venue: string | null;
  abstract: string | null;
  topics: string[];
  source_url: string;
  open_access_url: string | null;
  is_open_access: boolean;
  cited_by_count: number;
  work_type: string | null;
  is_mock: boolean;
  provenance: { metadata_source: string; source_record_url: string; retrieved_at: string };
  profile: ProfileOut;
  match?: MatchExplanation | null;
  /** Why the live recommender served this card (decks only). */
  why?: RecommendationWhy | null;
}

export type RecommendationKind =
  | 'looking_for'
  | 'similar_to_match'
  | 'interest'
  | 'impact'
  | 'recent'
  | 'search_rank';

export interface RecommendationWhy {
  kind: RecommendationKind;
  text: string;
  related_openalex_id: string | null;
  score: number;
  features: Record<string, number>;
}

/** An interest = a topic from OpenAlex's taxonomy (or, offline, a topic found in the bundled papers). */
export interface Topic {
  id: string;
  name: string;
  description?: string | null;
  /** OpenAlex keywords for the topic; used as "looking for" ideas. */
  keywords: string[];
  field?: string | null;
  subfield?: string | null;
  works_count?: number;
}

export type SearchMode = 'relevance' | 'latest' | 'most_cited';

export interface DeckResult {
  papers: Paper[];
  /** Served-candidate tracking for future evaluation (see CLAUDE.md). */
  algorithmVersion: string;
  sourceLabel: string;
  notice?: string;
  /** Search text actually used (cleaned "looking for"), if any. */
  query?: string;
  /** Short, user-facing note when ranking ran in a degraded mode. */
  rankingNotice?: string;
  /** Server-side deck log id (live recommender only). */
  deckId?: string;
}

/** Direct PDF links download on Android instead of opening, so they get their own row. */
export function isPdfUrl(url: string | null | undefined): boolean {
  return !!url && /(\.pdf($|[?#])|\/pdf(\/|$))/i.test(url);
}

/** A page that opens in the browser: the open-access landing page, else the DOI. */
export function paperLink(p: Paper): string {
  const oa = isPdfUrl(p.open_access_url) ? null : p.open_access_url;
  return oa ?? (p.doi ? `https://doi.org/${p.doi}` : p.source_url);
}

export function pdfLink(p: Paper): string | null {
  return isPdfUrl(p.open_access_url) ? p.open_access_url : null;
}

/** OpenAlex's abstract, else one recovered from Semantic Scholar or the open-access PDF. */
export function abstractOf(p: Paper): { text: string; source: AbstractSource; url: string | null } | null {
  if (p.abstract) return { text: p.abstract, source: 'openalex', url: null };
  const per = p.profile.personality;
  if (per?.recovered_abstract && per.abstract_source && per.abstract_source !== 'openalex') {
    return { text: per.recovered_abstract, source: per.abstract_source, url: per.abstract_url ?? null };
  }
  return null;
}

export const ABSTRACT_SOURCE_LABEL: Record<AbstractSource, string> = {
  openalex: 'OpenAlex',
  semantic_scholar: 'Semantic Scholar',
  pdf: 'the open-access PDF',
};

export function authorLine(p: Paper, max = 3): string {
  if (p.authors.length === 0) return 'Authors not listed';
  const names = p.authors.slice(0, max).map((a) => a.name);
  return p.authors.length > max ? `${names.join(', ')} et al.` : names.join(', ');
}
