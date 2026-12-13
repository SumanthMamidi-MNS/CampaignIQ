"""Deterministic detection of outputs a request explicitly asks for.

The LLM interpret stage can miss these (a small fallback model often does). Detection is
conservative: it needs explicit phrasing in the question, because samples that do not ask for a
test or a creative recommendation expect empty lists, and extra items count against the plan.
"""

from __future__ import annotations

import datetime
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


_MONTHS = {
    m: i
    for i, m in enumerate(
        "january february march april may june july august september october november december".split(), start=1
    )
}
_MONTH_RE = "|".join(list(_MONTHS) + [m[:3] for m in _MONTHS if m != "may"] + ["sept"])
_DATE = rf"(\d{{4}}-\d{{2}}-\d{{2}}|(?:{_MONTH_RE})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?)"
_RECORD_FEE = [
    re.compile(rf"\bset-?up\b[^.$]{{0,40}}?\$\s?{_NUM}", re.I),
    re.compile(rf"\$\s?{_NUM}\s+once\b", re.I),
]
_NO_FEE = re.compile(r"\bno\s+(?:set-?up|onboarding|platform|booking|production|review)\s+(?:fee|charge|cost)s?\b", re.I)
_SAMPLE = [
    re.compile(r"\b(\w+)\s+(?:distinct|unique)\s+eligible\s+\w+", re.I),
    re.compile(r"\b(?:needs?|requires?|must\s+book|takes)\s+(\d[\d,]*)\s+(?:assigned\s+)?(?:users|people|recipients|households|participants)\s+per\s+arm", re.I),
]
_AVAILABLE = [
    re.compile(r"\b(\w+)\s+available\s+per\s+arm\b", re.I),
    re.compile(r"\b(\w+)\s+per\s+arm\s+(?:are\s+)?available\b", re.I),
]
_DAILY = [
    re.compile(r"\b(\w+)\s+assigned\s+per\s+arm\s+(?:per|each)\s+day\b", re.I),
    re.compile(r"\bassign\s+(\w+)\s+per\s+arm\s+(?:per|each)\s+day\b", re.I),
    re.compile(r"\b(\w+)\s+per\s+arm\s+(?:per|each)\s+day\b", re.I),
]
_REVIEW = [
    re.compile(r"\ballow\s+(\w+)\s+(?:more\s+)?days?\s+after\s+delivery", re.I),
    re.compile(r"\b(\w+)\s+(?:more\s+)?days?\s+after\s+delivery", re.I),
]
_START = [
    re.compile(rf"\btest\s+slot\s+(?:is|starts?|begins)\s+(?:on\s+)?{_DATE}", re.I),
    re.compile(rf"\b(?:start\s+date\s+is|starts?|begins)\s+(?:on\s+)?{_DATE}", re.I),
]
_NEEDED_BY = [
    re.compile(rf"\b(?:report|reports|settle|settles|settled|ready|finish|finished|read\s*out|result|results)\b[^.?!]{{0,50}}?\bby\s+{_DATE}", re.I),
    re.compile(rf"{_DATE}\s+(?:result\s+)?deadline", re.I),
]


def parse_date(text: str, year: int | None) -> str | None:
    """ISO date from '2026-12-10', 'January 28' or 'Jan 28th' (the year comes from the as_of year)."""
    text = (text or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text
    m = re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?", text)
    if not m or year is None:
        return None
    key = m.group(1).lower()
    month = _MONTHS.get(key) or next((v for k, v in _MONTHS.items() if k.startswith(key[:3])), None)
    try:
        return datetime.date(year, month, int(m.group(2))).isoformat() if month else None
    except ValueError:
        return None


def _first_int(patterns, text: str) -> int | None:
    for p in patterns:
        for m in p.finditer(text):
            n = _to_int(m.group(1).replace(",", ""))
            if n is not None:
                return n
    return None


def _first_date(patterns, text: str, year: int | None) -> str | None:
    for p in patterns:
        for m in p.finditer(text):
            d = parse_date(m.group(1), year)
            if d:
                return d
    return None


def parse_quote_text(text: str, year: int | None = None) -> dict:
    """Test-quote fields stated in one passage (a request question or a limit record)."""
    q = text or ""
    fee = next((_to_float(m.group(1)) for p in _FEE + _RECORD_FEE if (m := p.search(q))), None)
    if fee is None and _NO_FEE.search(q):
        fee = 0.0
    return {
        "per_arm_usd": next((_to_float(m.group(1)) for p in _PER_ARM if (m := p.search(q))), None),
        "fees_usd": fee,
        "sample_per_arm": _first_int(_SAMPLE, q),
        "available_per_arm": _first_int(_AVAILABLE, q),
        "daily_per_arm": _first_int(_DAILY, q),
        "reporting_days": _first_int(_REVIEW + _SETTLE_DAYS, q),
        "delivery_days": _first_int(_DELIVERY_DAYS, q),
        "start_date": _first_date(_START, q, year),
        "result_needed_by": _first_date(_NEEDED_BY, q, year),
    }


def parse_test_pricing(question: str, records=None, as_of: str | None = None) -> dict | None:
    """Regex backup for the interpret stage: per-arm price, fees, sample, timing and the deadline.

    ``records`` is a list of (source_id, text) for visible limit records that may hold a signed quote
    (media floor per arm, setup once, N distinct eligible recipients, N available per arm, N assigned per
    arm per day, N days after delivery, the test slot date). Question text wins; a record fills the rest.
    Returns the same shape as the interpret `test_pricing` object, or None when no per-arm price is stated.
    """
    year = int(as_of[:4]) if as_of else None
    q = parse_quote_text(question or "", year)
    source = None
    rec: dict = {}
    for sid, text in records or []:
        r = parse_quote_text(text, year)
        if r["per_arm_usd"] is not None:
            rec, source = r, sid
            break
    if q["per_arm_usd"] is None and not rec:
        return None
    merged = dict(q)
    used_record = False
    for k, v in rec.items():
        if merged[k] is None and v is not None and (q["per_arm_usd"] is None or k not in ("per_arm_usd", "fees_usd")):
            merged[k] = v
            used_record = True
    if q["per_arm_usd"] is not None and not used_record:
        source = None
    arms = 2
    m = re.search(r"\b(two|three|four|2|3|4)[- ]arms?\b", question or "", re.I)
    if m:
        arms = _to_int(m.group(1)) or 2
    return {
        "per_arm_usd": merged["per_arm_usd"],
        "fees_usd": merged["fees_usd"] or 0.0,
        "arms": arms,
        "start_date": merged["start_date"],
        "sample_per_arm": merged["sample_per_arm"],
        "available_per_arm": merged["available_per_arm"],
        "daily_per_arm": merged["daily_per_arm"],
        "delivery_days": merged["delivery_days"],
        "review_days": merged["reporting_days"],
        "reporting_days": merged["reporting_days"],
        "result_needed_by": merged["result_needed_by"],
        "source_id": source,
    }


_ZERO_COUNT = re.compile(r"\bsettled\s+(?:outcome\s+)?count\s+(?:of|is|equals?|=)?\s*(?:zero|0)\b", re.I)
_AD_ID = re.compile(r"\bad_\d+\b")


def parse_zero_count_condition(question: str) -> str | None:
    """Ad id of a "follow-up test for ad_X only if the current cohort has a settled count of zero" sentence."""
    for sentence in re.split(r"(?<=[.?!])\s+", question or ""):
        if re.search(r"\bonly if\b", sentence, re.I) and _ZERO_COUNT.search(sentence) and re.search(r"\btests?\b", sentence, re.I):
            m = _AD_ID.search(sentence)
            if m:
                return m.group(0)
    return None


def detect_required_outputs(question: str) -> dict[str, bool]:
    """Which output kinds the question explicitly asks for."""
    q = _NOT_STRESS.sub(" ", question or "")
    test = _any(_TEST_PATTERNS, q) or parse_test_pricing(question) is not None
    creative = _any(_CREATIVE_PATTERNS[5:6], q) or test and _any(_CREATIVE_PATTERNS, q) or (
        _any(_CREATIVE_PATTERNS[:7], q) and bool(re.search(r"\b(?:recommend\w*|propos\w*|write|draft|specif\w*|sketch\w*|give|name)\b", q, re.I))
    )
    brief = _any(_BRIEF_PATTERNS, q) or bool(re.search(r"\bnew creative\b", q, re.I))
    return {"proposed_test": test, "creative_recommendation": bool(creative or brief), "new_creative_brief": brief}
