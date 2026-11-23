"""Hallucination checks for generated personality claims.

Rules (all applied to the abstract after prompt-injection sentences are removed):
1. Evidence quotes must be verbatim substrings of the source (case, whitespace and
   typographic quotes ignored) and at least MIN_QUOTE_WORDS long. Unverified quotes are
   removed; a claim needing evidence that has none left is dropped.
2. Every number in a claim's fact or persona text must appear in its verified quotes
   (the publication year from metadata is the only exception): no invented metrics.
3. Field-specific checks:
   - about_me: at most 40 words.
   - green flag "experimental": quote must report a result (number or result verb).
   - red flag "author_reported": quote must contain limitation language;
     "ai_inferred": allowed, labelled as such, but still tied to a verbatim quote.
   - looking_for: "demonstrated" needs verified evidence, otherwise it is downgraded to a
     labelled hypothesis; hypotheses may not contain numbers.
Everything dropped or downgraded is recorded in the GroundingReport.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from papercrush.profiles.schema import (
    ABOUT_ME_MAX_WORDS,
    MAX_LIST_ITEMS,
    Claim,
    ClaimBasis,
    Evidence,
    EvidenceSource,
    GreenFlag,
    LLMClaim,
    LLMGreenFlag,
    LLMLookingFor,
    LLMPersonalityOutput,
    LLMRedFlag,
    RedFlag,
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
_RESULT_CUES = re.compile(
    r"\b(outperform\w*|improv\w*|achiev\w*|state-of-the-art|surpass\w*|reduc\w*|faster|"
    r"better|gain\w*|speed-?up|accura\w*|exceed\w*|match\w*|competitive|new record)\b",
    re.IGNORECASE,
)
_TRANSLATE = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "“": '"',
        "”": '"',
        "–": "-",
        "—": "-",
        "−": "-",
        " ": " ",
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


def word_count(text: str) -> int:
    return len(text.split())


@dataclass
class GroundingReport:
    supported_claims: int = 0
    dropped: list[dict[str, str]] = field(default_factory=list)
    downgraded: list[dict[str, str]] = field(default_factory=list)
    removed_quotes: int = 0
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        total = self.supported_claims + len(self.dropped)
        return {
            "supported_claims": self.supported_claims,
            "dropped_claims": self.dropped,
            "downgraded_to_hypothesis": self.downgraded,
            "removed_quotes": self.removed_quotes,
            "supported_claim_rate": round(self.supported_claims / total, 3) if total else None,
            "notes": self.notes,
        }


@dataclass
class GroundedFields:
    about_me: Claim | None
    biggest_flex: Claim | None
    looking_for: list[Claim]
    green_flags: list[GreenFlag]
    red_flags: list[RedFlag]


class _Grounder:
    def __init__(self, abstract: str, publication_year: int | None) -> None:
        self.source = normalize_for_match(abstract)
        self.allowed = frozenset({str(publication_year)}) if publication_year else frozenset()
        self.report = GroundingReport()

    def _verified_quotes(self, quotes: list[str]) -> list[str]:
        good = [q.strip() for q in quotes if quote_supported(q, self.source)]
        self.report.removed_quotes += len(quotes) - len(good)
        return good

    def _drop(self, name: str, reason: str) -> None:
        self.report.dropped.append({"field": name, "reason": reason})

    def _check(self, name: str, c: LLMClaim, max_words: int | None) -> Claim | None:
        text, fact = c.persona_text.strip(), c.fact.strip()
        if not text or not fact:
            self._drop(name, "empty_text")
            return None
        if max_words is not None and word_count(text) > max_words:
            self._drop(name, "too_long")
            return None
        good = self._verified_quotes(c.evidence_quotes)
        if not good:
            self._drop(name, "no_verbatim_evidence")
            return None
        if not numbers_supported(f"{fact} {text}", good, self.allowed):
            self._drop(name, "unsupported_number")
            return None
        return Claim(
            text=text[:400],
            fact=fact[:400],
            basis=ClaimBasis.VERIFIED_QUOTE,
            evidence=[Evidence(source=EvidenceSource.ABSTRACT, quote=q[:800]) for q in good[:3]],
        )

    def claim(self, name: str, c: LLMClaim | None, *, max_words: int | None = None) -> Claim | None:
        if c is None:
            return None
        checked = self._check(name, c, max_words)
        if checked is not None:
            self.report.supported_claims += 1
        return checked

    def green_flag(self, name: str, g: LLMGreenFlag) -> GreenFlag | None:
        base = self._check(name, g, None)
        if base is None:
            return None
        if g.kind == "experimental" and not any(
            _RESULT_CUES.search(e.quote) or _NUMBER_RE.search(e.quote) for e in base.evidence
        ):
            self._drop(name, "experimental_without_reported_result")
            return None
        self.report.supported_claims += 1
        return GreenFlag(**base.model_dump(), kind=g.kind)

    def red_flag(self, name: str, r: LLMRedFlag) -> RedFlag | None:
        base = self._check(name, r, None)
        if base is None:
            return None
        if r.origin == "author_reported" and not any(
            _LIMITATION_CUES.search(e.quote) for e in base.evidence
        ):
            self._drop(name, "evidence_not_a_limitation")
            return None
        self.report.supported_claims += 1
        return RedFlag(**base.model_dump(), origin=r.origin)

    def looking_for(self, name: str, item: LLMLookingFor) -> Claim | None:
        text = item.persona_text.strip()
        if not text:
            self._drop(name, "empty_text")
            return None
        good = self._verified_quotes(item.evidence_quotes)
        demonstrated = not item.is_hypothesis
        if demonstrated and not good:
            self.report.downgraded.append({"field": name, "reason": "no_verbatim_evidence"})
            demonstrated = False
        if not numbers_supported(text, good if demonstrated else [], self.allowed):
            self._drop(name, "unsupported_number")
            return None
        if demonstrated:
            self.report.supported_claims += 1
        return Claim(
            text=text[:400],
            basis=ClaimBasis.VERIFIED_QUOTE if demonstrated else ClaimBasis.HYPOTHESIS,
            evidence=[Evidence(source=EvidenceSource.ABSTRACT, quote=q[:800]) for q in good[:3]],
        )


def ground_output(
    output: LLMPersonalityOutput, abstract: str, publication_year: int | None = None
) -> tuple[GroundedFields, GroundingReport]:
    """Ground every generated claim against the abstract."""
    g = _Grounder(abstract, publication_year)
    fields = GroundedFields(
        about_me=g.claim("about_me", output.about_me, max_words=ABOUT_ME_MAX_WORDS),
        biggest_flex=g.claim("biggest_flex", output.biggest_flex),
        looking_for=[
            c
            for i, item in enumerate(output.looking_for[:MAX_LIST_ITEMS])
            if (c := g.looking_for(f"looking_for[{i}]", item))
        ],
        green_flags=[
            c
            for i, item in enumerate(output.green_flags[:MAX_LIST_ITEMS])
            if (c := g.green_flag(f"green_flags[{i}]", item))
        ],
        red_flags=[
            c
            for i, item in enumerate(output.red_flags[:MAX_LIST_ITEMS])
            if (c := g.red_flag(f"red_flags[{i}]", item))
        ],
    )
    return fields, g.report
