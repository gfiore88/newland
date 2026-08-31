"""Local deterministic language detector for character-authored text (ADR-0025).

Provides conservative, offline language mismatch detection without external
APIs or cloud calls. Designed to avoid false positives on short labels, IDs,
and proper nouns while catching evident language mismatches in character state.
"""

from __future__ import annotations

import re
import unicodedata

# Arabic Unicode range regex (covers basic Arabic, Arabic supplement, presentation forms)
_ARABIC_PATTERN = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
_WORD_PATTERN = re.compile(r"[^\W\d_]+", re.UNICODE)

# High-frequency distinctive functional tokens per language
_STOPWORDS: dict[str, set[str]] = {
    "it": {
        "il", "lo", "la", "i", "gli", "le", "un", "uno", "una",
        "del", "dello", "della", "dei", "degli", "delle",
        "al", "allo", "alla", "ai", "agli", "alle",
        "dal", "dallo", "dalla", "dai", "dagli", "dalle",
        "nel", "nello", "nella", "nei", "negli", "nelle",
        "sul", "sullo", "sulla", "sui", "sugli", "sulle",
        "per", "tra", "fra", "con", "senza", "questo", "questa",
        "questi", "queste", "quello", "quella", "quelli", "quelle",
        "essere", "stato", "stata", "sono", "siamo", "siete", "era", "erano",
        "avere", "abbiamo", "avete", "hanno", "aveva", "avevano",
        "che", "chi", "cui", "quale", "quali", "perché", "perche",
        "quando", "come", "dove", "anche", "ancora", "già", "gia",
        "più", "piu", "molto", "poco", "tutto", "tutti", "tutta", "tutte",
        "niente", "nulla", "cosa", "cose", "mio", "mia", "miei", "mie",
        "tuo", "tua", "tuoi", "tue", "suo", "sua", "suoi", "sue",
        "nostro", "nostra", "nostri", "nostre", "vostro", "vostra", "vostri", "vostre",
        "loro", "mentre", "invece", "allora", "infatti", "quindi", "dopo", "prima",
        "durante", "sempre", "mai", "forse", "adesso", "ora", "qui", "qua", "ogni",
    },
    "en": {
        "the", "be", "to", "of", "and", "in", "that", "have", "it", "for",
        "not", "on", "with", "he", "as", "you", "do", "at", "this", "but",
        "his", "by", "from", "they", "we", "say", "her", "she", "or", "an",
        "will", "my", "one", "all", "would", "there", "their", "what", "so",
        "up", "out", "if", "about", "who", "get", "which", "go", "me", "when",
        "make", "can", "like", "time", "no", "just", "him", "know", "take",
        "into", "your", "good", "some", "could", "them", "see", "other", "than",
        "then", "now", "look", "only", "come", "its", "over", "think", "also",
        "back", "after", "use", "two", "how", "our", "work", "first", "well",
        "way", "even", "new", "want", "because", "any", "these", "give", "day",
        "most", "us", "is", "are", "was", "were", "been", "has", "had", "did",
        "does", "having", "should", "must",
    },
    "es": {
        "el", "la", "los", "las", "un", "una", "unos", "unas", "del", "al",
        "pero", "sino", "porque", "por", "para", "con", "sin", "sobre", "tras",
        "durante", "este", "esta", "estos", "estas", "ese", "esa", "esos", "esas",
        "aquel", "aquella", "aquellos", "aquellas", "esto", "eso", "aquello",
        "que", "quien", "quienes", "cual", "cuales", "donde", "cuando", "como",
        "ser", "estar", "haber", "tener", "hacer", "decir", "muy", "más", "mas",
        "menos", "mucho", "poco", "todo", "todos", "toda", "todas", "nada",
        "nadie", "nunca", "siempre", "también", "tambien", "tampoco", "ya",
        "aún", "aun", "hoy", "ayer", "mañana", "ahora", "aquí", "aqui", "allí",
        "alli", "mi", "mis", "tu", "tus", "su", "sus", "nuestro", "nuestra",
        "nuestros", "nuestras", "vuestro", "vuestra", "vuestros", "vuestras",
    },
}

# ISO-639-1 language names for error reporting and prompts
LANGUAGE_NAMES: dict[str, str] = {
    "it": "Italiano (Italian)",
    "en": "Inglese (English)",
    "es": "Spagnolo (Spanish)",
    "ar": "Arabo (Arabic)",
    "fr": "Francese (French)",
    "de": "Tedesco (German)",
}

MINIMUM_TEXT_LENGTH = 20
MINIMUM_WORD_COUNT = 3
MINIMUM_DISTINCT_HITS = 2


def normalize_token(token: str) -> str:
    """Normalize a token by lowercasing and removing accents for robust matching."""
    token = token.lower().strip()
    return "".join(
        c for c in unicodedata.normalize("NFD", token)
        if unicodedata.category(c) != "Mn"
    )


def is_arabic_script(text: str) -> bool:
    """Check if text contains predominantly Arabic characters."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    arabic_count = sum(1 for c in letters if _ARABIC_PATTERN.match(c))
    return (arabic_count / len(letters)) >= 0.3


def is_latin_script(text: str) -> bool:
    """Check if text contains predominantly Latin characters."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    latin_count = sum(1 for c in letters if "LATIN" in unicodedata.name(c, ""))
    return (latin_count / len(letters)) >= 0.5


def check_language_mismatch(
    text: str, expected_language: str
) -> tuple[bool, str | None]:
    """Conservatively check if text violates expected language with high confidence.

    Returns:
        (True, detected_language) if high-confidence mismatch detected.
        (False, None) if compliant, short, or ambiguous.
    """
    if not isinstance(text, str):
        return False, None

    cleaned = text.strip()
    if len(cleaned) < MINIMUM_TEXT_LENGTH:
        return False, None

    # Script-level checks (e.g. Arabic vs Latin)
    if expected_language == "ar":
        if is_latin_script(cleaned) and not is_arabic_script(cleaned):
            return True, "en/latin"
        return False, None

    if is_arabic_script(cleaned):
        if expected_language != "ar":
            return True, "ar"
        return False, None

    # Latin stopword functional token analysis
    tokens = [t.lower() for t in _WORD_PATTERN.findall(cleaned)]
    if len(tokens) < MINIMUM_WORD_COUNT:
        return False, None

    normalized_tokens = {normalize_token(t) for t in tokens}

    # Score each language
    hits_per_lang: dict[str, int] = {}
    for lang, stopwords in _STOPWORDS.items():
        norm_stopwords = {normalize_token(sw) for sw in stopwords}
        matching = normalized_tokens & norm_stopwords
        hits_per_lang[lang] = len(matching)

    expected_hits = hits_per_lang.get(expected_language, 0)
    
    # Check if a competing language has high confidence and expected language has zero
    for competing_lang, hits in hits_per_lang.items():
        if competing_lang == expected_language:
            continue
        if hits >= MINIMUM_DISTINCT_HITS and expected_hits == 0:
            return True, competing_lang
        # Strong dominance: competing has >= 3 and expected has at most 1 while competing is 3x higher
        if hits >= 3 and expected_hits <= 1 and (hits >= expected_hits * 3):
            return True, competing_lang

    return False, None
