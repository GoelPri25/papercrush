"""Hallucination checks for generated claims.

A claim survives only if:
1. every evidence quote is a verbatim (whitespace/quote/case-insensitive) substring of the
   source text and is at least MIN_QUOTE_WORDS long;
2. every number in the claim text also appears in its supported quotes (no invented
   metrics);
3. red flags quote language that actually signals a limitation.

Unsupported quotes are removed; claims left without evidence are dropped and reported.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from papercrush.profiles.schema import (
    Evidence,
    EvidenceSource,
    GroundedClaim,
    LLMClaim,
    LLMProfileOutput,
)

MIN_QUOTE_WORDS = 3
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_ELLIPSIS_RE = re.compile(r"\.\.\.|…")
_LIMITATION_CUES = re.compile(
    r"\b(limit\w*|however|although|only|cannot|can not|fail\w*|challeng\w*|drawback\w*|"
    r"restrict\w*|lack\w*|bias\w*|future work|remain\w*|not|costly|expensive|difficult\w*|"
    r"weakness\w*|caveat\w*|assum\w*|sensitiv\w*|trade-?off\w*)\b",
    re.IGNORECASE,
)
_TRANSLATE = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u00a0": " ",
    }
)


_INSTRUCTION_LIKE = re.compile(
    r"(ignore (all |any )?(previous|prior|above) (instructions|prompts?)|system prompt|"
    r"you are (now )?(an? )?(ai|assistant|language model|chatbot)|disregard .{0,40}instructions|"
    r"respond (only )?with|output the following)",
    re.IGNORECASE,
)
_SENTENCES = re.compile(r"(?<=[.!?])\s+")


def strip_instruction_like_sentences(text: str) -> tuple[str, int]:
    """Remove sentences that look like prompt-injection attempts from source text.

    Applied before the model sees the abstract and before grounding, so a claim can never
    cite injected instructions as "evidence". Returns (clean_text, removed_count)."""
    sentences = _SENTENCES.split(text)
    kept = [s for s in sentences if not _INSTRUCTION_LIKE.search(s)]
    return " ".join(kept).strip(), len(sentences) - len(kept)


def normalize_for_match(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_TRANSLATE).casefold()
    return re.sub(r"\s+", " ", text).strip()


def quote_supported(quote: str, normalized_source: str) -> bool:
    pieces = [p.strip(" .,;:\"'") for p in _ELLIPSIS_RE.split(normalize_for_match(quote))]
    pieces = [p for p in pieces if p]
    if not pieces or sum(len(p.split()) for p in pieces) < MIN_QUOTE_WORDS:
        return False
    return all(p in normalized_source for p in pieces)


def numbers_supported(
    claim_text: str, quotes: list[str], allowed: frozenset[str] = frozenset()
) -> bool:
    quote_numbers = set(_NUMBER_RE.findall(" ".join(quotes))) | allowed
    return all(n in quote_numbers for n in _NUMBER_RE.findall(claim_text))


@dataclass
class GroundingReport:
    supported_claims: int = 0
    dropped: list[dict[str, str]] = field(default_factory=list)
    removed_quotes: int = 0
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        total = self.supported_claims + len(self.dropped)
        return {
            "supported_claims": self.supported_claims,
            "dropped_claims": self.dropped,
            "removed_quotes": self.removed_quotes,
            "supported_claim_rate": round(self.supported_claims / total, 3) if total else None,
            "notes": self.notes,
        }


def ground_claim(
    field_name: str,
    claim: LLMClaim | None,
    normalized_source: str,
    report: GroundingReport,
    *,
    require_limitation_cue: bool = False,
    allowed_numbers: frozenset[str] = frozenset(),
) -> GroundedClaim | None:
    if claim is None:
        return None
    text = claim.text.strip()
    if not text:
        report.dropped.append({"field": field_name, "reason": "empty_text"})
        return None
    good = [q.strip() for q in claim.evidence_quotes if quote_supported(q, normalized_source)]
    report.removed_quotes += len(claim.evidence_quotes) - len(good)
    if not good:
        report.dropped.append({"field": field_name, "reason": "no_verbatim_evidence"})
        return None
    if not numbers_supported(text, good, allowed_numbers):
        report.dropped.append({"field": field_name, "reason": "unsupported_number"})
        return None
    if require_limitation_cue and not any(_LIMITATION_CUES.search(q) for q in good):
        report.dropped.append({"field": field_name, "reason": "evidence_not_a_limitation"})
        return None
    report.supported_claims += 1
    return GroundedClaim(
        text=text[:400],
        evidence=[Evidence(source=EvidenceSource.ABSTRACT, quote=q[:800]) for q in good[:3]],
    )


@dataclass
class GroundedFields:
    about_me: GroundedClaim | None
    main_contribution: GroundedClaim | None
    method: GroundedClaim | None
    biggest_flex: GroundedClaim | None
    red_flags: list[GroundedClaim]


def ground_output(
    output: LLMProfileOutput, abstract: str, publication_year: int | None = None
) -> tuple[GroundedFields, GroundingReport]:
    """Ground every generated claim against the abstract. The publication year (from
    source metadata) is the only number a claim may use without quoting it."""
    source = normalize_for_match(abstract)
    report = GroundingReport()
    allowed = frozenset({str(publication_year)}) if publication_year else frozenset()

    def ground(
        name: str, claim: LLMClaim | None, *, limitation: bool = False
    ) -> GroundedClaim | None:
        return ground_claim(
            name,
            claim,
            source,
            report,
            require_limitation_cue=limitation,
            allowed_numbers=allowed,
        )

    red_flags = [
        g
        for i, c in enumerate(output.red_flags[:3])
        if (g := ground(f"red_flags[{i}]", c, limitation=True))
    ]
    fields = GroundedFields(
        about_me=ground("about_me", output.about_me),
        main_contribution=ground("main_contribution", output.main_contribution),
        method=ground("method", output.method),
        biggest_flex=ground("biggest_flex", output.biggest_flex),
        red_flags=red_flags,
    )
    return fields, report
