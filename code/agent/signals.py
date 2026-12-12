"""Deterministic detection of outputs a request explicitly asks for.

The LLM interpret stage can miss these (a small fallback model often does). Detection is
conservative: it needs explicit phrasing in the question, because samples that do not ask for a
test or a creative recommendation expect empty lists, and extra items count against the plan.
"""

from __future__ import annotations

import re

_VERB = r"(?:price|assess|propos\w*|design\w*|sketch\w*|draft\w*|specif\w*|recommend\w*|outline\w*|plan\w*|set up|setup|write|suggest\w*|define\w*|give|describe|name|state|run|reserve\w*)"
_TEST_NOUN = r"(?:tests?|experiments?|a/b(?: test)?s?|split[- ]tests?|trials?|follow[- ]ups?)"
_NOT_STRESS = re.compile(r"\b(?:stress|unit|smoke|sanity)[- ]tests?\b|\btest-mode\b|\btest mode\b|\bstarter tests?\b|\bpass(?:es|ing)? the tests\b", re.I)

_TEST_PATTERNS = [
    re.compile(rf"\b{_VERB}\b[^.?!]{{0,60}}?\b{_TEST_NOUN}\b", re.I),
    re.compile(r"\b(?:two|2)[- ]arm\b", re.I),
    re.compile(r"\bcontrolled (?:test|experiment|comparison|trial)\b|\ba/b design\b|\bwhat to test next\b", re.I),
    re.compile(r"\bhow (?:would|should|could) (?:you|we|i|they) test\b", re.I),
    re.compile(r"\bdesign\w*\s+(?:a|an|the)?\s*(?:\w+\s+){0,2}comparison\b", re.I),
    re.compile(r"\bfollow[- ]?up that\b", re.I),
    re.compile(r"\btestable (?:sentence|claim|hypothesis|line|message)\b", re.I),
    re.compile(r"\b(?:justif\w*|warrant\w*|trigger\w*)\s+(?:a\s+)?(?:switch\w*|chang\w*)", re.I),
    re.compile(r"\bwhat (?:result|outcome|evidence|reading) would (?:justify|make|change|trigger)", re.I),
    re.compile(r"\bhow (?:you|we|they) would (?:evaluate|judge|measure|decide)\b[^.?!]{0,60}\b(?:edit|test|change|result)", re.I),
]
_CREATIVE_PATTERNS = [
    re.compile(r"\b(?:opening|first)[- ]shots?\b", re.I),
    re.compile(r"\bopening (?:edit|scene|frame|line|sentence|seconds?)\b", re.I),
    re.compile(r"\btimestamps?\b", re.I),
    re.compile(r"\b(?:copy|text) (?:line|sentence|edit|change|variant)s?\b", re.I),
    re.compile(r"\b(?:sentence|headline|tagline|caption|slogan)\b", re.I),
    re.compile(r"\bwhat (?:to|should) (?:keep|stay|remain) visible\b|\bkeep visible\b", re.I),
    re.compile(r"\bimage detail\b|\bimage edit\b|\bvisual (?:detail|change|edit)\b", re.I),
    re.compile(r"\b(?:message|delivery|verification|framing|copy)[- ](?:message )?(?:test|experiment)\b", re.I),
    re.compile(rf"\b{_VERB}\b[^.?!]{{0,40}}?\b(?:copy|messag\w+|still|framing|edit|opening|creative|headline|wording)\b", re.I),
]
_BRIEF_PATTERNS = [
    re.compile(r"\bcreative brief\b|\b(?:brief|concept) for (?:a |the )?(?:new|next)\b", re.I),
    re.compile(r"\b(?:write|draft|propos\w*|design\w*|sketch\w*|recommend\w*)\b[^.?!]{0,30}?\bnew (?:creative|ad|video|image|still)\b", re.I),
]


_CONDITIONAL = re.compile(r"\bonly if\b|\bunless\b|\bif (?:needed|necessary|required)\b|\bawaiting approval\b", re.I)


def _any(patterns, text: str) -> bool:
    """A pattern counts only when its sentence is not conditional ("only if the cohort ...")."""
    for sentence in re.split(r"(?<=[.?!])\s+", text):
        if _CONDITIONAL.search(sentence):
            continue
        if any(p.search(sentence) for p in patterns):
            return True
    return False


_NUM = r"(\d[\d,]*(?:\.\d+)?)"
_PER_ARM = [
    re.compile(rf"\$\s?{_NUM}(?:\s*-\s*|\s+)(?:of\s+media\s+)?(?:per|for\s+each|for\s+every|each|a)[- ]+arm", re.I),
    re.compile(rf"\beach\s+arm\s+(?:costs?|needs?|requires?|runs|takes|is\s+priced\s+at|is)\s+\$\s?{_NUM}", re.I),
    re.compile(rf"\barms?\s+(?:cost|are\s+priced\s+at|are)\s+\$\s?{_NUM}\s+each", re.I),
]
_FEE = [
    re.compile(rf"\$\s?{_NUM}\s+(?:one-time\s+|flat\s+)?(?:set-?up|onboarding|platform|booking|production|review)\s+(?:fee|charge|cost)", re.I),
    re.compile(rf"\b(?:set-?up|onboarding|platform|booking|production|review)\s+(?:fee|charge|cost)s?\s+(?:of|is|at|:)?\s*\$\s?{_NUM}", re.I),
    re.compile(rf"\bplus\s+(?:a\s+)?(?:one-time\s+)?\$\s?{_NUM}\s+(?:fee|charge)", re.I),
]
_SETTLE_DAYS = [
    re.compile(r"\b(\w+)\s+days?\s+(?:to\s+(?:settle|report|read\s*out)|for\s+results?|to\s+get\s+results?)", re.I),
    re.compile(r"\b(?:settle|settles|settled|report|reports)\s+(?:in|after|within)\s+(\w+)\s+days?", re.I),
    re.compile(r"\bresults?\s+(?:take|takes|need|needs)\s+(\w+)\s+days?", re.I),
]
_DELIVERY_DAYS = [
    re.compile(r"\b(\w+)\s+days?\s+(?:of\s+delivery|to\s+deliver|of\s+delivering)", re.I),
    re.compile(r"\bdeliver(?:y|s|ing)?\s+(?:takes|over|for|runs)\s+(\w+)\s+days?", re.I),
]
WORD_NUMBERS = {
    w: i
    for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
}


def _to_float(tok: str) -> float | None:
    try:
        return float(tok.replace(",", ""))
    except ValueError:
        return None


def _to_int(tok: str) -> int | None:
    tok = tok.lower()
    if tok in WORD_NUMBERS:
        return WORD_NUMBERS[tok]
    return int(tok) if tok.isdigit() else None


def parse_test_pricing(question: str) -> dict | None:
    """Regex backup for the interpret stage: per-arm price, one-time fee, arms and settle/delivery days.

    Returns the same shape as the interpret `test_pricing` object, or None when no per-arm price is stated.
    """
    q = question or ""
    per_arm = next((_to_float(m.group(1)) for p in _PER_ARM if (m := p.search(q))), None)
    if per_arm is None:
        return None
    fees = next((_to_float(m.group(1)) for p in _FEE if (m := p.search(q))), None)
    arms = 2
    m = re.search(r"\b(two|three|four|2|3|4)[- ]arms?\b", q, re.I)
    if m:
        arms = _to_int(m.group(1)) or 2
    reporting = next((_to_int(m.group(1)) for p in _SETTLE_DAYS if (m := p.search(q))), None)
    delivery = next((_to_int(m.group(1)) for p in _DELIVERY_DAYS if (m := p.search(q))), None)
    return {
        "per_arm_usd": per_arm,
        "fees_usd": fees or 0.0,
        "arms": arms,
        "delivery_days": delivery,
        "reporting_days": reporting,
        "result_needed_by": None,
    }


def detect_required_outputs(question: str) -> dict[str, bool]:
    """Which output kinds the question explicitly asks for."""
    q = _NOT_STRESS.sub(" ", question or "")
    test = _any(_TEST_PATTERNS, q) or parse_test_pricing(question) is not None
    creative = _any(_CREATIVE_PATTERNS[5:6], q) or test and _any(_CREATIVE_PATTERNS, q) or (
        _any(_CREATIVE_PATTERNS[:7], q) and bool(re.search(r"\b(?:recommend\w*|propos\w*|write|draft|specif\w*|sketch\w*|give|name)\b", q, re.I))
    )
    brief = _any(_BRIEF_PATTERNS, q) or bool(re.search(r"\bnew creative\b", q, re.I))
    return {"proposed_test": test, "creative_recommendation": bool(creative or brief), "new_creative_brief": brief}
