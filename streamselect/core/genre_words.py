"""Genre WORDS in other languages, for strings no exact-match table can hold.

``filter_utils._GENRE_NORM`` maps whole strings ("دراما" -> Drama). Providers
send combinations instead: "Comedy طنز اجتماعی", "طبيعة ثقافي علوم وثائقي
رومانسي دراما", "Drama درام | اجتماعی" — and the same word in Arabic
presentation forms ("ﺩﺭاﻣﺎ") that compare unequal to the plain letters. Each
distinct string became its own genre tag, so the filter list carried hundreds
of rows for about thirty genres (user report: "dozens of arabic drama and
comedy").

:func:`resolve_genres` (below) folds a string with
:func:`fold_text` and looks up each word here. Values are canonical genres
(``filter_utils.KNOWN_GENRES``) only — a word with no honest canonical genre
("programme", "Iranian series") is simply absent, and a string with no known
word passes through unchanged (capture generously).

This is also the natural home for showing genres in the user's language later:
the canonical value is the identity, and a translation is a display concern.
"""
from __future__ import annotations

import re
import unicodedata

#: Arabic diacritics (harakat), tatweel and zero-width marks: invisible in
#: display, different in comparison.
_STRIP_RE = re.compile("[ً-ٰٟـ​-‏‪-‮⁦-⁩]")

#: Word separators seen in provider genre strings: space, Arabic comma, pipe,
#: middle dot, slash, backslash, ampersand, plus ASCII punctuation.
WORD_SPLIT_RE = re.compile(r"[\s،؛|·/\\&,;:.()\[\]\-]+")


#: Letters Persian and Arabic write differently for the same sound: Persian
#: yeh/keheh and Arabic alef maksura compare unequal to Arabic yeh/kaf.
_LETTER_FOLD = str.maketrans({"\u06CC": "\u064A", "\u0649": "\u064A", "\u06A9": "\u0643"})


def fold_text(s: str) -> str:
    """Comparable form: NFKC (presentation forms -> letters), marks stripped,
    Persian/Arabic letter variants unified, lower case."""
    s = _STRIP_RE.sub("", unicodedata.normalize("NFKC", s)).translate(_LETTER_FOLD)
    return s.strip().lower()


#: Two-word phrases, checked before single words.
GENRE_PHRASES: dict[str, str] = {
    "خيال علمي": "Science Fiction",
    "رسوم متحركة": "Animation",
    "تلفزيون الواقع": "Reality",
    "توك شو": "Talk Show",
    "سيرة ذاتية": "Biography",
    "علمی تخیلی": "Science Fiction",
    "تاک شو": "Talk Show",
    "هیجان انگیز": "Thriller",
}

#: Single words. Keys are :func:`fold_text` forms. Only words whose genre is
#: obvious (user report: "error on the side of caution not merging or
#: blending anything questionable") — so "social", "cultural", "entertainment"
#: are deliberately absent.
GENRE_WORDS: dict[str, str] = {
    # ── Arabic ────────────────────────────────────────────────────────────
    "دراما": "Drama", "الدراما": "Drama", "درامي": "Drama", "درامية": "Drama",
    "كوميدي": "Comedy", "كوميديا": "Comedy", "كوميدية": "Comedy", "الكوميديا": "Comedy",
    "رومانسي": "Romance", "رومانسية": "Romance", "رومانسيه": "Romance",
    "وثائقي": "Documentary", "وثائقية": "Documentary", "وثائقيات": "Documentary",
    "رعب": "Horror", "اكشن": "Action", "أكشن": "Action",
    "اثارة": "Thriller", "إثارة": "Thriller", "تشويق": "Thriller",
    "جريمة": "Crime", "جريمه": "Crime", "غموض": "Mystery",
    "تاريخي": "History", "تاريخية": "History", "حرب": "War", "حربي": "War",
    "عائلي": "Family", "عائلية": "Family", "اطفال": "Kids", "أطفال": "Kids",
    "انمي": "Anime", "أنمي": "Anime", "مغامرة": "Adventure", "مغامرات": "Adventure",
    "فانتازيا": "Fantasy", "خيال": "Fantasy",
    "موسيقي": "Music", "موسيقى": "Music", "غنائي": "Music", "غنائية": "Music",
    "رياضي": "Sports", "رياضة": "Sports", "رياضية": "Sports",
    "سياسي": "Politics", "سياسية": "Politics",
    "إخباري": "News", "اخباري": "News", "أخبار": "News", "اخبار": "News",
    "حواري": "Talk Show", "واقع": "Reality",
    "مسابقات": "Game Show", "ويسترن": "Western",
    # ── Persian ───────────────────────────────────────────────────────────
    "درام": "Drama",
    "کمدی": "Comedy", "طنز": "Comedy",
    "خانوادگی": "Family", "عاشقانه": "Romance", "جنایی": "Crime",
    "ترسناک": "Horror", "اکشن": "Action", "هیجانی": "Thriller", "معمایی": "Mystery",
    "تاریخی": "History", "جنگی": "War", "مستند": "Documentary",
    "انیمیشن": "Animation", "فانتزی": "Fantasy",
    "ماجراجویی": "Adventure", "موزیکال": "Music", "ورزشی": "Sports",
    "سیاسی": "Politics", "کودک": "Kids", "کودکان": "Kids",
    # R1 (confirmed): Arabic/Persian TV calls a family-and-
    # society drama series "social"; "police" is a crime series.
    "اجتماعي": "Drama", "اجتماعية": "Drama", "إجتماعي": "Drama", "جتماعي": "Drama",
    "احتماعي": "Drama", "ملودرام": "Drama", "social": "Drama", "پلیسی": "Crime",
    "انيميشن": "Animation", "ریلیتی": "Reality",
    # ── European and English words (single words of compound strings) ────
    "sitcom": "Comedy", "draama": "Drama", "melodramat": "Drama",
    "rikos": "Crime", "biograf": "Biography", "dokument": "Documentary", "sportowy": "Sports",
    "historyczny": "History",
    "underhållning": "Entertainment", "nöje": "Entertainment", "rozrywka": "Entertainment",
    "rozrywkowy": "Entertainment", "popkultur": "Talk Show", "kändisar": "Talk Show",
}

#: Whole strings approved one by one (user report, "Unclear Genre Tags"
#: R2): translations a word table cannot express — phrases, or one string
#: naming two genres.
GENRE_STRINGS: dict[str, tuple[str, ...]] = {
    "teen drama": ("Drama",), "psychologiczny": ("Drama",), "obyczajowy": ("Drama",),
    "urdu drama": ("Drama",), "dramat obyczajowy": ("Drama",), "kostiumowy": ("Drama", "History"),
    "kriminalare": ("Crime",), "szpiegowski": ("Thriller",),
    "thriller. intriga": ("Thriller",), "وإثار": ("Thriller",),
    "nachrichten": ("News",), "nyhed": ("News",), "animering": ("Animation",),
    "sci-fi och fantasy": ("Sci-Fi & Fantasy",),
    "action og eventyr": ("Action & Adventure",), "spielshow": ("Game Show",),
    "stand up": ("Stand-Up Comedy",), "kabaret": ("Comedy",), "kabarety": ("Comedy",),
    "komedija sitkom": ("Comedy",), "سيتكوم": ("Comedy",), "mockumentary": ("Comedy",),
    "musical": ("Music",), "pioseneki": ("Music",), "كرة القدم": ("Sports",),
    "دفاع مقدس": ("War",), "عروسكي": ("Kids",), "نمايش عروسكي": ("Kids",),
    "naturaleza": ("Documentary",), "naturaleza documental": ("Documentary",),
    "paradokument": ("Reality",), "tosi-tv": ("Reality",), "metamorfoza": ("Reality",),
    "randkowy show": ("Reality",), "استعداديابي": ("Reality",),
    "مسابقه ، رئاليتي شو": ("Game Show", "Reality"),
    "pembe dizi": ("Soap Opera", "Romance"), "love": ("Romance",),
    "show": (), "bio": ("Biography",),          # bare "Show": a format word
    # R3: broadcaster "entertainment" labels -> Entertainment;
    # pop culture / celebrities are celebrity talk shows.
    "games سرگرمی": ("Entertainment",),
}

#: Values a provider put in its genre field that are not genres (R5): format
#: words, episode labels, descriptions. They resolve to NO genre.
NOT_GENRES: frozenset[str] = frozenset({
    "broadcast", "film", "mini-série", "مسلسل", "مسلسل تلفزيوني تركي", "kort",
    "hindi season 14", "ook bekend als gtst", "الدوافع والظروف", "في حارة",
    "صانعي المحتوى",
})

#: A streaming service a provider wrote into its genre field (R5).
GENRE_FIELD_PLATFORMS: dict[str, str] = {"gain": "GAİN"}

#: A "genre" this many words long with no genre word in it is a description.
DESCRIPTION_MIN_WORDS = 6

#: Words a CATEGORY name uses for a kind of title, in many languages: ordinary
#: dictionary words, never one source's category names. Read only by
#: :func:`genres_in_category_name`. A word that is also a genre elsewhere
#: (``_GENRE_NORM``, ``GENRE_WORDS``) is not repeated here.
CATEGORY_WORDS: dict[str, str] = {
    word: genre for genre, words in {
        "Kids": "kinderen kinderfilm kinderfilms kinderfilme barnfilm barnfilmer barnefilm "
                "børnefilm lapset lasten enfants niños ninos infantil infantiles crianças criancas "
                "bambini figli copii dzieci bajki bajka dětské detské çocuk cocuk çocuklar "
                "fëmijë femije djeca deca dječji djecji detsa деца дети детские παιδικά للاطفال",
        "Christmas": "christmas xmas noël noel kerst kerstmis kerstfilm kerstfilms weihnacht "
                     "weihnachten weihnachts weihnachtsfilme navidad natale natal julfilm julfilmer "
                     "świąteczne swiateczne božićni bozicni vánoční vianočné karácsonyi crăciun "
                     "craciun рождество рождественские коледа χριστούγεννα χριστουγεννιάτικα",
        "Animation": "cartoon cartoons cartoni crtani zeichentrick zeichentrickfilme tekenfilm "
                     "tekenfilms tegnefilm tegnefilmer kreskówki мультфильмы",
        "Fantasy": "fantaisie fantastisch fantastische",
        "Religious": "religious bible biblical biblique bíblico biblico quran koran قرآن القرآن",
    }.items() for word in words.split()
}

# Keys are compared in folded form, so fold them once here: an entry typed
# with a Persian yeh still matches a string written with an Arabic one.
GENRE_WORDS = {fold_text(k): v for k, v in GENRE_WORDS.items()}
GENRE_PHRASES = {fold_text(k): v for k, v in GENRE_PHRASES.items()}
GENRE_STRINGS = {fold_text(k): v for k, v in GENRE_STRINGS.items()}
NOT_GENRES = frozenset(fold_text(k) for k in NOT_GENRES)
CATEGORY_WORDS = {fold_text(k): v for k, v in CATEGORY_WORDS.items()}


def platform_named_as_genre(segment: str) -> str | None:
    """The platform a genre field actually names ("GAİN"), or None."""
    return GENRE_FIELD_PLATFORMS.get(fold_text(segment).replace("i̇", "i"))


def words_to_genres(folded: str) -> list[str]:
    """Canonical genres named by the words of an already-folded string, in order."""
    words = [w for w in WORD_SPLIT_RE.split(folded) if w]
    out: list[str] = []
    i = 0
    while i < len(words):
        pair = f"{words[i]} {words[i + 1]}" if i + 1 < len(words) else ""
        if pair and pair in GENRE_PHRASES:
            out.append(GENRE_PHRASES[pair])
            i += 2
            continue
        word = words[i]
        genre = GENRE_WORDS.get(word)
        if genre is None and word.startswith("و") and len(word) > 2:
            genre = GENRE_WORDS.get(word[1:])        # "و" = "and", written joined
        if genre is not None:
            out.append(genre)
        i += 1
    return out


def resolve_genres(segment: str) -> list[str]:
    """One raw genre segment -> its canonical genre(s). The ingestion resolver.

    Whole-string match first (:func:`normalize_genre`, after folding Arabic
    presentation forms and marks). A string that is not itself a known genre
    or one of its names in another language (``genre_translations``) is then
    read word by word (this module's word tables), so "Comedy طنز
    اجتماعی" yields Comedy and Drama and "Comedy | Drama | Romance" yields
    three, instead of each becoming a genre of its own. Latin text folds only
    when every word is a genre. A string with no known word passes through
    unchanged (capture generously) — except an approved not-a-genre value, a
    platform name, or a six-plus-word description, which resolve to none.
    """
    from streamselect.core.genre_translations import with_also
    return with_also(_resolve(segment))


def _resolve(segment: str) -> list[str]:
    from streamselect.core.filter_utils import (_GENRE_NORM, _KNOWN_GENRES_LOWER, html,
                                          normalize_genre)
    from streamselect.core.genre_translations import TRANSLATED

    direct = normalize_genre(segment)
    if direct.lower() in _KNOWN_GENRES_LOWER:
        return [_KNOWN_GENRES_LOWER[direct.lower()]]
    folded = fold_text(html.unescape(segment))
    if direct == "" or _GENRE_NORM.get(folded) == "":
        return []          # a format word ("TV programme", "برنامج"): no genre
    canon = _GENRE_NORM.get(folded) or _KNOWN_GENRES_LOWER.get(folded)
    if canon:
        return [canon]
    if folded in GENRE_STRINGS:
        return list(GENRE_STRINGS[folded])
    if folded in NOT_GENRES or platform_named_as_genre(segment):
        return []
    if folded in TRANSLATED:
        return [TRANSLATED[folded]]
    words = [w for w in WORD_SPLIT_RE.split(folded) if w]
    found: list[str] = []
    for word in words:                                # any language, in order
        hit = (_GENRE_NORM.get(word) or _KNOWN_GENRES_LOWER.get(word)
               or GENRE_WORDS.get(word) or TRANSLATED.get(word))
        if hit:
            found.append(hit)
    if not found and len(words) >= DESCRIPTION_MIN_WORDS and not words_to_genres(folded):
        return []          # a synopsis in the genre field, not a genre
    if segment.isascii() and len(found) < len(words):
        # Latin text folds only when EVERY word is a genre ("Comedy | Drama |
        # Romance"); "Teen Drama" or "Action og eventyr" stay as they are.
        return [direct]
    found += words_to_genres(folded)
    seen: set[str] = set()
    out = [g for g in found if not (g in seen or seen.add(g))]
    return out or [direct]


#: The most words one genre name has ("sci-fi og fantasy" is three).
_LONGEST_NAME = 5
#: "And" between two genres: "SCI-FI ET FANTAISIE" is the one genre Sci-Fi & Fantasy.
_AND_WORDS = frozenset({"&", "+", "and", "et", "y", "e", "i", "en", "und", "og", "och", "si", "și", "ve", "и", "και", "و"})


def genres_in_category_name(category: str | None) -> list[str]:
    """The kinds of title a movie or series category names among other words.

    ``filter_utils.genres_from_category`` reads a piece that IS a genre
    ("HORROR"); this reads the pieces where the genre is one word of several
    ("KINDER FILME", "DANSKE BØRNEFILM"). The longest name wins, so "ACTION &
    ADVENTURE MOVIES" is that one genre and not two. For movies and series only:
    on a live channel "Religious" is a category users exclude.
    """
    from streamselect.core.filter_utils import (_GENRE_NORM, _GENRE_SEG_SEP_RE, _KNOWN_GENRES_LOWER,
                                          _split_compound, recognized_genre)
    from streamselect.core.genre_translations import TRANSLATED, with_also

    def named(text: str) -> str | None:
        for table in (_GENRE_NORM, _KNOWN_GENRES_LOWER, GENRE_PHRASES, GENRE_WORDS, CATEGORY_WORDS, TRANSLATED):
            if text in table:
                return table[text]              # "" = a format word ("tv show")
        return None

    # {Action, Adventure} -> "Action & Adventure", for each combined genre there is.
    combined = {frozenset(named(half.lower()) or half for half in g.split(" & ")): g
                for g in _KNOWN_GENRES_LOWER.values() if " & " in g}
    out: list[str] = []
    for piece in _split_compound((category or "").strip("# ")):
        for leaf in _GENRE_SEG_SEP_RE.split(piece):
            if not leaf.strip() or recognized_genre(leaf):
                continue
            words = [w for w in (w.strip("()[].:;|·،؛\"'") for w in fold_text(leaf).split()) if w]
            i, before = 0, None                 # before: the genre an "and" would join on to
            while i < len(words):
                if words[i] in _AND_WORDS and before:
                    i += 1
                    continue
                step, joined = 1, i > 0 and words[i - 1] in _AND_WORDS
                for size in range(min(_LONGEST_NAME, len(words) - i), 0, -1):
                    text = " ".join(words[i:i + size])
                    genre = named(text)
                    if genre is None and size == 1 and text.startswith("و") and len(text) > 3:
                        genre = named(text[1:])         # "و" = "and", written joined
                    if genre is not None:
                        step = size
                        both = combined.get(frozenset({before, genre})) if joined else None
                        if both:
                            out.remove(before)
                            genre = both
                        if genre and genre not in out:
                            out.append(genre)
                        break
                before = genre or None
                i += step
    return with_also(concerts_are_music(out, category or ""))


#: A stage show: the French "SPECTACLE / CONCERT" label holds stand-up specials
#: and ceremonies, not music (owner, 2026-12-13).
_STAGE_SHOW_RE = re.compile(r"\bspectacles?\b", re.IGNORECASE)


def concerts_are_music(genres: list[str], label: str) -> list[str]:
    """*genres* read from a category *label*, with the concert rule applied.

    A concert is music too, so Concerts brings Music as a second genre. Under a
    stage-show label ("SPECTACLE / CONCERT") the word means a live show, so it
    gives no Concerts and no Music.
    """
    if "Concerts" not in genres:
        return genres
    if _STAGE_SHOW_RE.search(label or ""):
        return [g for g in genres if g != "Concerts"]
    return genres if "Music" in genres else [*genres, "Music"]
