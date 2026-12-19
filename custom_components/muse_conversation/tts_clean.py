"""Speech preparation for the Muse conversation integration.

Muse replies arrive as Markdown, with unit symbols, and occasionally with an
appended placeholder such as ``[[hatch_widget:widget-...]]``. The chat log
should keep all of that; the Assist TTS stage needs clean, speakable plain
text instead.

The function :func:`sanitize_for_speech` is deliberately plain Python without
dependencies or Home Assistant imports so it can be tested on its own. The
rules live in the lists below and can be extended without touching the logic.

Note: the unit and abbreviation rules target German (the assistant language
in the setup this was written for). Other languages still get the placeholder
and Markdown cleanup.
"""

from __future__ import annotations

import re

# Fallback when nothing speakable is left after cleanup (for example a reply
# that only carried a widget placeholder).
FALLBACK_SPEECH = "Dazu habe ich gerade leider nichts zu sagen."

# Placeholders Muse (or its tools) may append to a reply.
# Observed case: [[hatch_widget:widget-<uuid>]]
PLACEHOLDER_PATTERNS = (
    r"\[\[[^\[\]]*\]\]",  # double square brackets, e.g. [[hatch_widget:...]]
    r"\{\{[^{}]*\}\}",    # double curly braces, e.g. {{...}}
)

_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_CODE_FENCE_RE = re.compile(r"^\s*(```|~~~).*$", re.MULTILINE)
_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
_QUOTE_RE = re.compile(r"^\s{0,3}>\s?", re.MULTILINE)
_BULLET_RE = re.compile(r"^\s*[-*+\u2022]\s+", re.MULTILINE)
_ORDERED_RE = re.compile(r"^\s*\d+[.)]\s+", re.MULTILINE)
_RULE_RE = re.compile(r"^\s*(?:[-*_]\s*){3,}$", re.MULTILINE)
_TABLE_SEP_RE = re.compile(
    r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{1,}:?\s*\|?\s*$", re.MULTILINE
)
_HTML_TAG_RE = re.compile(
    r"</?(?:br|p|b|i|strong|em|code|span|div|li|ul|ol)\b[^>]*>", re.IGNORECASE
)
# Leftover emphasis markers: backticks, asterisks, underscores.
_EMPHASIS_RE = re.compile(r"[*_`]+")
_THOUSANDS_RE = re.compile(r"(?<=\d)\.(?=\d{3}(?!\d))")

# Emotion/direction tags Muse puts in front of a sentence, e.g. [lustig] or
# [traurig]. They must reach TTS verbatim, so they are parked behind
# private-use placeholders while the rest of the text is cleaned.
_SINGLE_BRACKET_RE = re.compile(r"\[[^\[\]\n]{1,60}\]")
_TAG_TEMPLATE = "\ue000{}\ue001"
_TAG_SENTINEL_RE = re.compile("\ue000(\\d+)\ue001")
_TAG_ONLY_LINE_RE = re.compile(r"(?:\ue000\d+\ue001\s*)+")

# Symbols a German voice would otherwise read in English or skip.
_SYMBOL_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(\d)\s*°\s*C\b"), r"\1 Grad Celsius"),
    (re.compile(r"(\d)\s*°\s*F\b"), r"\1 Grad Fahrenheit"),
    (re.compile(r"°\s*C\b"), "Grad Celsius"),
    (re.compile(r"°\s*F\b"), "Grad Fahrenheit"),
    (re.compile(r"(\d)\s*%"), r"\1 Prozent"),
    (re.compile(r"\s*%"), " Prozent"),
    (re.compile(r"(\d)\s*km\s*/\s*h\b", re.IGNORECASE), r"\1 Kilometer pro Stunde"),
    (re.compile(r"(\d)\s*m\s*/\s*s\b", re.IGNORECASE), r"\1 Meter pro Sekunde"),
    (re.compile(r"(\d)\s*mm\b"), r"\1 Millimeter"),
    (re.compile(r"(\d)\s*cm\b"), r"\1 Zentimeter"),
    (re.compile(r"(\d)\s*km\b"), r"\1 Kilometer"),
    (re.compile(r"(\d)\s*m²\b"), r"\1 Quadratmeter"),
    (re.compile(r"(\d)\s*m³\b"), r"\1 Kubikmeter"),
    (re.compile(r"(\d)\s*°\b"), r"\1 Grad"),
    (re.compile(r"(\d)\s*€"), r"\1 Euro"),
    (re.compile(r"€\s*(\d)"), r"Euro \1"),
    (re.compile(r"€"), "Euro"),
)

# Abbreviations a voice would spell out letter by letter.
_ABBREVIATION_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bz\.\s?B\.", re.IGNORECASE), "zum Beispiel"),
    (re.compile(r"\bz\.\s?T\.", re.IGNORECASE), "zum Teil"),
    (re.compile(r"\bd\.\s?h\.", re.IGNORECASE), "das heißt"),
    (re.compile(r"\bu\.\s?a\.", re.IGNORECASE), "unter anderem"),
    (re.compile(r"\bca\.", re.IGNORECASE), "circa"),
    (re.compile(r"\bbzw\."), "beziehungsweise"),
    (re.compile(r"\bggf\."), "gegebenenfalls"),
    (re.compile(r"\busw\."), "und so weiter"),
    (re.compile(r"\bNr\.\s?"), "Nummer "),
)


def _protect_tags(text: str) -> tuple[str, list[str]]:
    """Park single-bracket tags like [lustig] behind private-use placeholders."""
    tags: list[str] = []

    def _park(match: re.Match[str]) -> str:
        tags.append(match.group(0))
        return _TAG_TEMPLATE.format(len(tags) - 1)

    return _SINGLE_BRACKET_RE.sub(_park, text), tags


def _restore_tags(text: str, tags: list[str]) -> str:
    """Put the parked tags back exactly as they were written."""
    return _TAG_SENTINEL_RE.sub(lambda match: tags[int(match.group(1))], text)


def _line_to_sentence(line: str) -> str:
    """Return one line as a sentence, adding closing punctuation."""
    line = line.strip()
    if not line:
        return ""
    if line[-1] in ",;:":
        # A line break is a pause for speech, not a punctuation mark.
        line = line[:-1].rstrip() + "."
    elif line[-1] not in ".!?\u2026\"\u00bb\u201c)":
        line += "."
    return line


def sanitize_for_speech(text: str) -> str:
    """Turn Muse's reply into speakable plain text for the TTS stage.

    Callers pass the result to ``IntentResponse.async_set_speech`` while the
    chat log keeps the unmodified original.
    """
    if not isinstance(text, str) or not text.strip():
        return ""

    work = text.replace("\r\n", "\n").replace("\r", "\n")

    # 1. Drop placeholders entirely.
    for pattern in PLACEHOLDER_PATTERNS:
        work = re.sub(pattern, " ", work)

    # 2. Convert Markdown to plain text.
    work = _IMAGE_RE.sub(" ", work)
    work = _LINK_RE.sub(r"\1", work)
    work = _CODE_FENCE_RE.sub("", work)
    work = _HEADING_RE.sub("", work)
    work = _QUOTE_RE.sub("", work)
    work = _RULE_RE.sub("", work)
    work = _TABLE_SEP_RE.sub("", work)
    work = _HTML_TAG_RE.sub(" ", work)
    work = _BULLET_RE.sub("", work)
    work = _ORDERED_RE.sub("", work)
    # Strip the outer pipes of optional Markdown tables before flattening.
    work = re.sub(r"(?m)^\s*\|", "", work)
    work = re.sub(r"(?m)\|\s*$", "", work)
    work = work.replace("|", ", ")
    work = _EMPHASIS_RE.sub("", work)

    # 3. Park single-bracket tags ([lustig], [traurig]) so they stay verbatim.
    work, tags = _protect_tags(work)

    # 4. Drop thousands separators (1.000 -> 1000); keep the decimal comma.
    work = _THOUSANDS_RE.sub("", work)

    # 5. Spell out units and abbreviations.
    for regex, replacement in _SYMBOL_RULES:
        work = regex.sub(replacement, work)
    for regex, replacement in _ABBREVIATION_RULES:
        work = regex.sub(replacement, work)

    # 6. Join lines as sentences. A line that only carries one or more tags
    #    stays as it is and gets no closing period.
    parts: list[str] = []
    for line in work.split("\n"):
        line = line.strip()
        if not line:
            continue
        if _TAG_ONLY_LINE_RE.fullmatch(line):
            parts.append(line)
        else:
            parts.append(_line_to_sentence(line))
    work = " ".join(parts)

    # 7. Collapse whitespace and punctuation spacing.
    work = re.sub(r"\s+", " ", work).strip()
    work = re.sub(r"\s+([,.;:!?])", r"\1", work)
    work = re.sub(r"\(\s+", "(", work)
    work = re.sub(r"\s+\)", ")", work)

    # 8. Put the tags back, then fall back if nothing speakable is left.
    work = _restore_tags(work, tags)

    return work or FALLBACK_SPEECH
