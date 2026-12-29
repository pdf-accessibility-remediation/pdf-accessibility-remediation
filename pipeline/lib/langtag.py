"""langtag.py: check and tidy a BCP 47 language tag (the /Lang values a screen reader uses to pick a voice).

    norm('en_US') -> 'en-US'     norm(' EN ') -> 'en'     norm('english') -> None (not a tag: a person decides)

Only spelling is tidied (separator, case, spaces); a value that is not a tag after that is never guessed at.
apply.py normalises /Lang values with it (veraPDF rule 7.2-29); decide.py checks the work order's document.lang.
"""

import re

_TAG = re.compile(
    r'[a-z]{2,3}(?:-[a-z]{3}){0,3}'  # language (with extlang); 4-8 letter subtags are never assigned
    r'(?:-[A-Z][a-z]{3})?'  # script
    r'(?:-(?:[A-Z]{2}|\d{3}))?'  # region
    r'(?:-(?:[a-z0-9]{5,8}|\d[a-z0-9]{3}))*'  # variants
    r'(?:-[a-wyz0-9](?:-[a-z0-9]{2,8})+)*'  # extensions
    r'(?:-x(?:-[a-z0-9]{1,8})+)?'  # private use
    r'|x(?:-[a-z0-9]{1,8})+'
)  # private use only


def norm(value):
    """The tag in canonical case with '-' separators, or None if it is not a well-formed BCP 47 tag."""
    parts = re.split(r'[-_]', str(value).strip())
    if not parts or not all(parts) or ' ' in str(value).strip():
        return None
    out = [parts[0].lower()]
    for p in parts[1:]:
        if len(p) == 4 and p.isalpha() and out[-1] != 'x':
            out.append(p.title())  # script: Latn, Hant
        elif (len(p) == 2 and p.isalpha() or len(p) == 3 and p.isdigit()) and out[-1] != 'x':
            out.append(p.upper())  # region
        else:
            out.append(p.lower())
    tag = '-'.join(out)
    return tag if _TAG.fullmatch(tag) else None


# Language names for people (the app's pages name a language, never its code): the tags the pipeline writes. The one
# BCP 47 → name table (review/ocr.py's tables are keyed by Tesseract's codes).
NAMES = {
    'en': 'English',
    'fr': 'French',
    'de': 'German',
    'es': 'Spanish',
    'pt': 'Portuguese',
    'it': 'Italian',
    'nl': 'Dutch',
    'la': 'Latin',
    'haw': 'Hawaiian',
    'tl': 'Tagalog',
    'fil': 'Filipino',
    'ilo': 'Ilokano',
    'bik': 'Bikol',
    'vi': 'Vietnamese',
    'id': 'Indonesian',
    'ms': 'Malay',
    'mi': 'Māori',
    'sm': 'Samoan',
    'to': 'Tongan',
    'ja': 'Japanese',
    'ko': 'Korean',
    'zh': 'Chinese',
    'zh-Hant': 'Chinese (Traditional)',
    'zh-Hans': 'Chinese (Simplified)',
    'ar': 'Arabic',
    'he': 'Hebrew',
    'ru': 'Russian',
    'el': 'Greek',
    'th': 'Thai',
    # #118 (language tagging): every language the language step may write, so the pages never show a code
    'ja-Latn': 'Japanese (Romanized)',
    'zh-Latn': 'Chinese (Romanized)',
    'ko-Latn': 'Korean (Romanized)',
    'sa': 'Sanskrit',
    'sa-Latn': 'Sanskrit (Romanized)',
    'pi': 'Pali',
    'pi-Latn': 'Pali (Romanized)',
    'yue': 'Cantonese',
    'mh': 'Marshallese',
    'chk': 'Chuukese',
    'pon': 'Pohnpeian',
    'pau': 'Palauan',
    'ch': 'Chamorro',
    'ty': 'Tahitian',
    'fj': 'Fijian',
    'gil': 'Gilbertese',
    'ceb': 'Cebuano',
    'hil': 'Hiligaynon',
    'pam': 'Kapampangan',
    'pag': 'Pangasinan',
    'war': 'Waray',
    'bo': 'Tibetan',
    'mn': 'Mongolian',
    'hi': 'Hindi',
    'ur': 'Urdu',
    'fa': 'Persian',
    'tr': 'Turkish',
    'km': 'Khmer',
    'my': 'Burmese',
    'lo': 'Lao',
    'ug': 'Uyghur',
    'ain': 'Ainu',
    'ryu': 'Okinawan',
    'sv': 'Swedish',
    'da': 'Danish',
    'no': 'Norwegian',
    'pl': 'Polish',
    'cs': 'Czech',
    'hu': 'Hungarian',
    'fi': 'Finnish',
    'grc': 'Ancient Greek',
    # #137 (dropped language answers): tags the prompt names or the AI gave with good reason, once refused
    'yue-Latn': 'Cantonese (Romanized)',
    'grc-Latn': 'Ancient Greek (Romanized)',
    'tpi': 'Tok Pisin',
    # #137, #140: words the stricter line-end join gives back as candidates (Javanese on performing, Anindilyakwa on translation)
    'jv': 'Javanese',
    'aoi': 'Anindilyakwa',
    # #137, round 11: languages the AI named in the 27 reference books' answers (3 or more word forms each) and the
    # table lacked, each checked in the IANA language subtag registry (File-Date 2026-09-17). A specific language
    # stays itself, never its macrolanguage (bcl is Central Bikol, not bik). Not added: btk, a collection code
    # ("Batak languages"), not a language.
    'bcl': 'Central Bikol',
    'ban': 'Balinese',
    'su': 'Sundanese',
    'min': 'Minangkabau',
    'aly': 'Alyawarr',
    'bbc': 'Batak Toba',
    'mak': 'Makasar',
    'rar': 'Rarotongan',
    'ks': 'Kashmiri',
    'kk': 'Kazakh',
    'jv-Latn': 'Javanese (Latin script)',  # jv has no Suppress-Script (it has its own script too): kept as written
    'ryu-Latn': 'Okinawan (Romanized)',
    'bo-Latn': 'Tibetan (Romanized)',
    'hi-Latn': 'Hindi (Romanized)',
    'ar-Latn': 'Arabic (Romanized)',
    'ks-Latn': 'Kashmiri (Romanized)',
    'kk-Latn': 'Kazakh (Romanized)',
    'el-Latn': 'Greek (Romanized)',  # Patrick (6f): "pharmakon" answered el-Latn on cadaverous, refused before
    # #227 (deferral variance): languages the AI named in the paid runs' answers and the table lacked, checked in the same
    # registry. Not added: nah, a collection code ("Nahuatl languages").
    'cr': 'Cree',
    'is': 'Icelandic',
    'sr': 'Serbian',
    'ta': 'Tamil',
    'te': 'Telugu',
    'yi': 'Yiddish',
    'aut': 'Austral',
    'bug': 'Buginese',
    'ckt': 'Chukot',
    'enm': 'Middle English',
    'hak': 'Hakka Chinese',
    'hmn': 'Hmong',
    'kaw': 'Kawi',
    'kpg': 'Kapingamarangi',
    'kue': 'Kuman',
    'ljp': 'Lampung Api',
    'mad': 'Madurese',
    'meu': 'Motu',
    'mgu': 'Mailu',
    'mrl': 'Mortlockese',
    'nan': 'Min Nan Chinese',
    'nci': 'Classical Nahuatl',
    'non': 'Old Norse',
    'piv': 'Vaeakau-Taumako',
    'pkp': 'Pukapuka',
    'pmt': 'Tuamotuan',
    'puw': 'Puluwatese',
    'rkh': 'Rakahanga-Manihiki',
    'sco': 'Scots',
    'tkp': 'Tikopia',
    'uli': 'Ulithian',
    'woe': 'Woleaian',
    'yap': 'Yapese',
    'lo-Latn': 'Lao (Romanized)',
    'hmn-Latn': 'Hmong (Romanized)',
    'th-Latn': 'Thai (Romanized)',
    'te-Latn': 'Telugu (Romanized)',
    'ta-Latn': 'Tamil (Romanized)',
    'ru-Latn': 'Russian (Romanized)',
    'hak-Latn': 'Hakka Chinese (Romanized)',
    'kaw-Latn': 'Kawi (Romanized)',
    'nan-Latn': 'Min Nan Chinese (Romanized)',
    # #227 (212b): named in the holdout books' answers. Not added: pup, a language no book there holds.
    'bi': 'Bislama',
    'mpj': 'Martu Wangka',
    'rtm': 'Rotuman',
    'bn': 'Bengali',
    'bn-Latn': 'Bengali (Romanized)',
    'he-Latn': 'Hebrew (Romanized)',
    # #227 (274): left out by #137. "Pidgin" is the name used in Hawaiʻi. The parentheses also keep the name out of from_name and
    # of the search for a language in a book's title (langfilter.suggest_target_lang).
    'hwc': 'Hawaiʻi Creole English (Pidgin)',
    'qaa': 'Placeholder (local use)',
}

# The table's languages whose Suppress-Script in the IANA registry is Latn (File-Date 2026-09-17): for them a "-Latn"
# script subtag says nothing (BCP 47 says to leave it out), so "ms-Latn" is read as "ms" (#137, round 11). Romanizations of
# languages written in another script keep it (ja-Latn, bo-Latn, ryu-Latn), as does a language with no Suppress-Script.
SUPPRESS_LATN = {
    'ch',
    'cs',
    'da',
    'de',
    'en',
    'es',
    'fi',
    'fj',
    'fr',
    'hu',
    'id',
    'is',
    'it',
    'la',
    'mh',
    'ms',
    'nl',
    'no',
    'pl',
    'pt',
    'sm',
    'sv',
    'tl',
    'to',
    'tpi',
    'tr',
    'vi',
}
ONLY_LATN = {
    'hwc'
}  # the registry names no script, and the language is written in no other: "hwc-Latn" is read as "hwc" (#227)


def without_suppressed_script(tag):
    """'ms-Latn' → 'ms' (the script the registry suppresses for that language, or the only one it has); any other value unchanged."""
    if isinstance(tag, str):
        parts = tag.split('-')
        if len(parts) == 2 and parts[1] == 'Latn' and parts[0] in SUPPRESS_LATN | ONLY_LATN:
            return parts[0]
    return tag


# ISO 639-2 three-letter codes whose language has a two-letter ISO 639-1 code: BCP 47 uses the shortest (jpn → ja). The
# languages above and their neighbours; a three-letter code not listed here is left as it is (haw, chk, pon have no
# two-letter code).
SHORT = {
    'eng': 'en',
    'fra': 'fr',
    'fre': 'fr',
    'deu': 'de',
    'ger': 'de',
    'spa': 'es',
    'por': 'pt',
    'ita': 'it',
    'nld': 'nl',
    'dut': 'nl',
    'lat': 'la',
    'tgl': 'tl',
    'vie': 'vi',
    'ind': 'id',
    'msa': 'ms',
    'may': 'ms',
    'mri': 'mi',
    'mao': 'mi',
    'smo': 'sm',
    'ton': 'to',
    'jpn': 'ja',
    'kor': 'ko',
    'zho': 'zh',
    'chi': 'zh',
    'ara': 'ar',
    'heb': 'he',
    'rus': 'ru',
    'ell': 'el',
    'gre': 'el',
    'tha': 'th',
    'san': 'sa',
    'pli': 'pi',
    'mah': 'mh',
    'cha': 'ch',
    'tah': 'ty',
    'fij': 'fj',
    'bod': 'bo',
    'tib': 'bo',
    'mon': 'mn',
    'hin': 'hi',
    'urd': 'ur',
    'fas': 'fa',
    'per': 'fa',
    'tur': 'tr',
    'khm': 'km',
    'mya': 'my',
    'bur': 'my',
    'lao': 'lo',
    'uig': 'ug',
    'swe': 'sv',
    'dan': 'da',
    'nor': 'no',
    'pol': 'pl',
    'ces': 'cs',
    'cze': 'cs',
    'hun': 'hu',
    'fin': 'fi',
    'jav': 'jv',
    'isl': 'is',
    'ice': 'is',
    'srp': 'sr',
    'tam': 'ta',
    'tel': 'te',
    'yid': 'yi',
    'cre': 'cr',
    'bis': 'bi',
    'ben': 'bn',
}
DEPRECATED = {'iw', 'in', 'jw', 'ji', 'mo'}  # replaced by he, id, jv, yi, ro


def shortest(tag):
    """The tag with its primary language subtag in its shortest form ('jpn-Latn' → 'ja-Latn'), or None if not a tag."""
    t = norm(tag) if tag else None
    if not t:
        return None
    parts = t.split('-')
    parts[0] = SHORT.get(parts[0], parts[0])
    return '-'.join(parts)


def valid_part(tag):
    """True for a tag the language step may write: well formed and in canonical case, its language subtag in its shortest
    form, not deprecated, and a language this module can name (or qaa, reserved for local use). Refuses 'jp', 'cn',
    'eng', 'iw' (review 02, L2)."""
    if not isinstance(tag, str) or norm(tag) != tag or shortest(tag) != tag:
        return False
    parts = tag.split('-')
    if parts[0] in DEPRECATED:
        return False
    if parts[0] == 'qaa':
        return True
    return name(tag) is not None and (
        len(parts) == 1 or f'{parts[0]}-{parts[1]}' in NAMES or len(parts[1]) == 2 or parts[1].isdigit()
    )


def name(tag):
    """A language tag's name ('en-US' → 'English', 'zh-Hant-TW' → 'Chinese (Traditional)'), or None when the table has no
    name for it (the caller says so in words, never shows the code)."""
    t = norm(tag) if tag else None
    if not t:
        return None
    parts = t.split('-')
    if len(parts) > 1 and f'{parts[0]}-{parts[1]}' in NAMES:
        return NAMES[f'{parts[0]}-{parts[1]}']
    return NAMES.get(parts[0])


_REG = {}


def _registry():
    """The IANA Language Subtag Registry's subtags (lib/langtag_registry.json, File-Date 2026-11-18, downloaded from IANA
    on 2026-11-27 and converted by tools/langtag_registry.py: each variant with its Prefix tags, each deprecated region with
    its Preferred-Value), loaded once."""
    if not _REG:
        import json, os

        with open(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), 'langtag_registry.json'), encoding='utf-8'
        ) as f:
            _REG.update(json.load(f))
    return _REG


# "Custom tag"'s refusal (Patrick, round 08): the review server's 400 reply and the page's own fallback say the same
CUSTOM_REFUSED = (
    'This is not a valid language tag. A tag is a language code, sometimes followed by a script or region, '
    'such as ja-Latn or haw.'
)
NO_VOICE_SCRIPTS = {'zyyy', 'zxxx', 'zzzz'}  # common, unwritten, unknown: no script to read (review 07, M3)


def _private_region(r):
    """AA, QM-QZ, XA-XZ and ZZ: the regions BCP 47 leaves to private use."""
    r = r.lower()
    return r in ('aa', 'zz') or len(r) == 2 and (r[0] == 'q' and 'm' <= r[1] <= 'z' or r[0] == 'x')


CUSTOM_COLLECTION = (
    'This tag names a group of languages, not one language. Choose the language itself.'  # Patrick, round 10
)
CUSTOM_DEPRECATED = 'This tag is no longer in use.'
CUSTOM_MESSAGES = {'invalid': CUSTOM_REFUSED, 'collection': CUSTOM_COLLECTION, 'deprecated': CUSTOM_DEPRECATED}


def custom(value):
    """A person's own language tag ("Custom tag" on the review page, Patrick 6g): the canonical tag, or None (see
    custom_why for why)."""
    return custom_why(value)[0]


def custom_why(value):
    """(the canonical tag, None) when value is a well-formed BCP 47 tag of registered subtags (a language, then optionally
    a script, a region and variants; no extensions or private use), else (None, why): 'invalid', 'collection' or
    'deprecated' (CUSTOM_MESSAGES words each for the page). Canonical as the pipeline's other tags: case, the shortest
    language subtag, a deprecated language, region or variant replaced by its preferred value, a suppressed script left
    out ('ms-Latn' → 'ms', 'en-Latn-US' → 'en-US').
    Refused as invalid (review 07, M3): tags with no voice to switch to (und, mul, mis, zxx: the registry's special scope),
    the scripts Zyyy, Zxxx and Zzzz, private use (qaa-qtz, Qaaa-Qabx, AA, QM-QZ, XA-XZ, ZZ), a variant given twice, and a
    variant whose registered Prefix the tag before it doesn't start with ('fr-hepburn'; 'ja-Latn-hepburn' passes; a
    variant with no Prefix fits any tag, RFC 5646 §3.1.8). Refused as a collection (round 10, review 09 L1): a language
    whose Scope is collection ("Bihari languages"), which no voice reads. Refused as deprecated (round 10): a deprecated
    language, region, script or variant with no replacement (vaidika, CS)."""
    t = norm(value) if isinstance(value, str) else None
    if not t:
        return None, 'invalid'
    reg = _registry()
    parts = t.split('-')
    dep = reg.get('deprecated') or {}
    lang = SHORT.get(parts[0], parts[0])
    info = reg['language'].get(lang)
    if info is None or lang == 'qaa':
        return None, 'invalid'
    if isinstance(info, dict) and info.get('deprecated'):
        if not info.get('preferred'):
            return None, 'deprecated'
        lang = info['preferred']
        info = reg['language'].get(lang, 0)
    if isinstance(info, dict) and info.get('scope') in ('special', 'private-use'):
        return None, 'invalid'
    if isinstance(info, dict) and info.get('scope') == 'collection':
        return None, 'collection'
    rest, out = parts[1:], [lang]
    if rest and len(rest[0]) == 4 and rest[0].isalpha():
        sc = rest[0].lower()
        if sc not in reg['script'] or sc in NO_VOICE_SCRIPTS or sc.startswith('qa'):
            return None, 'invalid'
        if sc in (dep.get('script') or {}):
            if not dep['script'][sc]:
                return None, 'deprecated'
            sc = dep['script'][sc]
        if not (isinstance(info, dict) and str(info.get('suppress', '')).lower() == sc):
            out.append(sc.title())
        rest = rest[1:]
    if rest and (len(rest[0]) == 2 and rest[0].isalpha() or len(rest[0]) == 3 and rest[0].isdigit()):
        rg = (
            reg['region'].get(rest[0].lower(), None)
            if isinstance(reg['region'], dict)
            else (0 if rest[0].lower() in reg['region'] else None)
        )
        if rg is None or _private_region(rest[0]):
            return None, 'invalid'
        if isinstance(rg, dict) and rg.get('deprecated'):
            if not rg.get('preferred'):
                return None, 'deprecated'
            out.append(rg['preferred'])
        else:
            out.append(rest[0])
        rest = rest[1:]
    seen = set()
    for v in rest:
        vl = v.lower()
        if vl in (dep.get('variant') or {}):
            if not dep['variant'][vl]:
                return None, 'deprecated'
            vl = dep['variant'][vl]
        if vl in seen:
            return None, 'invalid'
        seen.add(vl)
        variants = reg['variant']
        if vl not in variants:
            return None, 'invalid'
        prefixes = variants.get(vl) if isinstance(variants, dict) else []
        before = '-'.join(out).lower()
        if prefixes and not any(before == p.lower() or before.startswith(p.lower() + '-') for p in prefixes):
            return None, 'invalid'
        out.append(vl)
    tag = '-'.join(out)
    return (norm(tag), None) if norm(tag) else (None, 'invalid')


def registered(tag):
    """True for a tag custom() would give back unchanged: a person's custom tag the executor may write."""
    return isinstance(tag, str) and custom(tag) == tag


# A language's name written where a code belongs ("Hawaiian", "Marshallese "): the code, only when the name has one
# certain meaning (#118; review 02 of the scoping: hawaii3 writes "Hawaii", "Hawaiian", "Marshallese"). "Hawaii" is the
# place's name, used by that publisher for the language; no other place name is read as a language.
NAME_ALIASES = {
    'hawaii': 'haw',
    'hawai': 'haw',
    "hawai'i": 'haw',
    'hawaiʻi': 'haw',
    'hawai‘i': 'haw',
    'olelo hawaii': 'haw',
    'ʻōlelo hawaiʻi': 'haw',
    'mandarin': 'zh',
    'chinese': 'zh',
    'cantonese': 'yue',
    'ponapean': 'pon',
}


def from_name(value):
    """The code for a language name written as a value ('Hawaiian' → 'haw', 'Japanese' → 'ja'), case and spaces ignored;
    None for anything else (never guessed)."""
    v = ' '.join(str(value or '').split()).strip().lower()
    if not v:
        return None
    if v in NAME_ALIASES:
        return NAME_ALIASES[v]
    plain = {n.lower(): c for c, n in NAMES.items() if '(' not in n and c != 'qaa'}
    return plain.get(v)


# ------------------------------------------------------------------ a publisher's language name on its words
# Moved unchanged from apply.py (review 12, C): the review page shows the value a kept tag writes, from the same rule.
NON_LATIN = {
    'ja',
    'zh',
    'ko',
    'yue',
    'ru',
    'uk',
    'bg',
    'sr',
    'mk',
    'be',
    'el',
    'ar',
    'fa',
    'ur',
    'he',
    'yi',
    'th',
    'lo',
    'km',
    'my',
    'hi',
    'mr',
    'ne',
    'bn',
    'ta',
    'te',
    'kn',
    'ml',
    'gu',
    'pa',
    'si',
    'ka',
    'hy',
    'am',
    'bo',
    'mn',
}
POLYNESIAN = {
    'mi',
    'to',
    'sm',
    'ty',
    'rap',
    'mrq',
    'mqm',
    'mrv',
    'mnv',
    'rar',
    'niu',
    'tkl',
    'tvl',
    'wls',
    'fud',
    'pkp',
}  # Polynesian languages (review 10, L1; Rennell-Bellona is mnv, review 12)


def name_misfit(code, text):
    """Why a language's name written as /Lang doesn't fit its words (review 08, M4), or None when nothing local says so:
    the script differs (a Latin-script language on Chinese characters, or the reverse), most words are Hawaiian in shape
    for a language that isn't Hawaiian or another Polynesian one ("Hungarian" on "Kaleo Mahoe Akana"), or a Hawaiian tag
    holds a word Hawaiian can't spell (the letter guard: "Sustʻāinable") or mostly English words. Never a guess at the
    right language: a person decides."""
    from lib import ocrwords, langcands

    words = [
        w for w in (ocrwords.core(x) for x in str(text or '').split()) if len(w) >= 2 and any(ch.isalpha() for ch in w)
    ]
    if not words:
        return None
    p = code.split('-')[0].lower()
    other = langcands.other_script(text)
    if other and p not in NON_LATIN:
        return f'its words are in {other}'
    if not other and p in NON_LATIN:
        return 'its words are in Latin script'
    if p == 'haw':
        bad = [w for w in words if ocrwords.not_hawaiian_letters(w)]
        if bad:
            return f'"{bad[0]}" is not spelled with Hawaiian letters'
        eng = [w for w in words if langcands.in_english(w) and not ocrwords.hawaiian_shape(w)]
        return (
            'most of its words are English' if len(eng) * 2 > len(words) else None
        )  # "Oʻahu, a Giant Military Base" (review 10, L2)
    if p in POLYNESIAN or p == 'hwc':
        return None  # Māori, Tongan, Samoan …: Hawaiian-shaped words are theirs too (review 10, L1); so are Pidgin's (#227)
    haw = [w for w in words if ocrwords.hawaiian_shape(w) and not langcands.in_english(w)]
    return 'its words look Hawaiian' if len(haw) * 2 >= len(words) else None


def _plain(x):
    import unicodedata

    return ''.join(c for c in unicodedata.normalize('NFD', str(x or '')) if not unicodedata.combining(c)).casefold()


CONFLICT_MIN_FORMS = (
    2  # 114/114s: one word form is never enough to question a code (cov30r's 3 warnings were all one-form false alarms)
)
SAME_LANGUAGE = (
    {'fil', 'tl'},
)  # 114: Filipino is the standard form of Tagalog; an explanation naming either names the code's own
HWC = 'hwc:'  # #227 (274): Hawaiʻi Creole English in an explanation, whatever it is called there
_HWC_SAID = re.compile(
    r"(?<!\w)hawai(?:ian|\W?i(?:['’]?s)?)\s+(?:local\s+|plantation\s+)?(?:pidgin|creole)(?:\s+english)?(?!\w)"
)  # "Hawaiian Pidgin", "Hawaiʻi Creole English": not Hawaiian
# The names and places another people's pidgin or creole goes by, as _plain() writes them. One list for the question about a code (below) and for
# the words the AI calls Pidgin but leaves untagged (#227, 290 and 291). A name that isn't here is still seen by its ending ("Tahitian
# pidgin": _UNLISTED), but says less, since a word such as "American" ends so too.
OTHER_PIDGINS = (
    'aboriginal',
    'african',
    'atlantic',
    'australian',
    'bahamian',
    'bajan',
    'barbadian',
    'belize',
    'belizean',
    'cameroon',
    'cameroonian',
    'canton',
    'cantonese',
    'cape verdean',
    'caribbean',
    'china',
    'chinese',
    'chinook',
    'fiji',
    'fijian',
    'french',
    'ghana',
    'ghanaian',
    'guinea',
    'guinean',
    'guyanese',
    'haitian',
    'jamaica',
    'jamaican',
    'liberian',
    'louisiana',
    'mauritian',
    'melanesia',
    'melanesian',
    'micronesian',
    'new guinean',
    'nigeria',
    'nigerian',
    'pacific',
    'papuan',
    'portuguese-based',
    'queensland',
    'samoan',
    'seychelles',
    'solomon',
    'solomons',
    'south seas',
    'strait',
    'trinidadian',
    'vanuatu',
    # the Pacific and Asia, Africa and the Indian Ocean, the Caribbean and the Americas, as scholarly books name them
    'bonin',
    'bougainville',
    'guam',
    'hong kong',
    'kimberley',
    'kiribati',
    'macau',
    'micronesia',
    'nauru',
    'new britain',
    'new caledonia',
    'new zealand',
    'ngatik',
    'norfolk',
    'northern territory',
    'philippine',
    'philippines',
    'pitcairn',
    'roper river',
    'samoa',
    'shanghai',
    'south sea',
    'straits',
    'yokohama',
    'zamboanga',
    'africa',
    'cape verde',
    'gambia',
    'gold coast',
    'liberia',
    'mauritius',
    'reunion',
    'seselwa',
    'seychellois',
    'sierra leone',
    'antigua',
    'bahamas',
    'barbados',
    'dominica',
    'dutch',
    'dutch-based',
    'french-based',
    'grenada',
    'guadeloupe',
    'guyana',
    'haiti',
    'lucia',
    'martinique',
    'spanish',
    'spanish-based',
    'suriname',
    'tobago',
    'trinidad',
    'virgin',
)
# Pidgins and creoles with a name of their own: in "Kriol, a creole" the second word isn't Hawaiʻi's either
_OWN_NAME = re.compile(
    r'(?<!\w)(?:beach-la-mar|chabacano|chavacano|chinook jargon|gullah|kamtok|kreyol|kriol|krio|kristang|papiament[ou]|pijin|pitkern|sranan|tayo|unserdeutsch)(?!\w)'
)
_O = '|'.join(re.escape(x) for x in OTHER_PIDGINS)
_PC = r'(?:pidgin|creole)(?:\s+english)?(?!\w)'
_OTHER_CREOLE = re.compile(
    rf"(?<!\w)(?:(?:{_O})(?:['’]?s)?[\s-]+(?:(?:coast|islands?|islander|speakers?)(?:['’]s?)?\s+)?{_PC}|{_PC}\s+(?:of|in|(?:spoken|used)\s+in)\s+(?:the\s+)?"
    rf'(?:papua\s+new\s+|papua\s+|new\s+|(?:north|south|west)(?:ern)?\s+|torres\s+|st\.?\s+|saint\s+)?(?:{_O})(?!\w)(?!\s+origin)|beche-de-mer(?!\w))'
)
_UNLISTED = re.compile(rf'(?<!\w)(?!hawaiian|woman|human)\w{{3,}}(?:an|ese)\s+{_PC}')
_CREOLE = re.compile(r'(?<!\w)(?:pidgin|creole)(?!\w)')


def _says_hwc(e, others):
    """The explanation of a word tagged hwc, with "Hawaiian Pidgin" and the like replaced by HWC. "Pidgin" or "creole" alone means the same
    unless another language is named with it ("Tok Pisin, a creole"). Another people's ("Melanesian pidgin", "Chinese pidgin English")
    is taken out: it names neither Hawaiʻi's nor Chinese."""
    e = _UNLISTED.sub(' ', _OTHER_CREOLE.sub(' ', _HWC_SAID.sub(HWC, e)))
    return (
        e
        if _OWN_NAME.search(e) or any(re.search(r'(?<!\w)' + re.escape(o) + r'(?!\w)', e) for o in others)
        else _CREOLE.sub(HWC, e)
    )


def code_conflicts(forms):
    """The language codes in one book that their own explanations contradict (#227): [{lang, name, says, says_name, forms
    (indexes), named, of}]. A code is listed when it covers CONFLICT_MIN_FORMS word forms or more, at least half of their
    explanations name one other language, and none names the code's own (or a language in SAME_LANGUAGE with it). Judged per
    code, never per form: a single explanation often names a second language for a good reason (a Chinese title with an
    English gloss). English is never the other language, for the same reason. Only the AI's own undecided tags count: a form a
    person decided, a rule decided or the PDF tagged is left out. It says that a code needs a person. It never changes one."""
    groups = {}
    for i, f in enumerate(forms or []):
        if (
            isinstance(f, dict)
            and f.get('tag')
            and f.get('lang')
            and not f.get('rule')
            and not f.get('current')
            and not f.get('decided')
            and not f.get('custom')
        ):
            groups.setdefault(f['lang'], []).append((i, _plain(f.get('evidence'))))
    base = lambda n: _plain(str(n).split(' (')[0])
    names = {}
    for code, n in NAMES.items():
        if code not in ('en', 'qaa'):
            names.setdefault(HWC if code == 'hwc' else base(n), (code, n))
    others = [n for n in names if n not in (HWC, 'hawaiian')]
    out = []
    for lang, rows in groups.items():
        own = HWC if lang.split('-')[0] == 'hwc' else base(name(lang) or '')
        rows = [(i, _says_hwc(e, others) if own == HWC else _HWC_SAID.sub(HWC, e)) for i, e in rows]
        if not own or len(rows) < CONFLICT_MIN_FORMS:
            continue
        kin = next((g for g in SAME_LANGUAGE if lang.split('-')[0] in g), {lang.split('-')[0]})
        owns = {own} | {base(name(c) or '') for c in kin} - {''}
        says = lambda n, e: n in e if n == HWC else re.search(r'(?<!\w)' + re.escape(n) + r'(?!\w)', e)
        if any(says(o, e) for o in owns for _, e in rows):
            continue
        n, other = max(
            ((sum(1 for _, e in rows if says(o, e)), o) for o in names if not any(o in w or w in o for w in owns)),
            default=(0, ''),
        )
        if n and n * 2 >= len(rows):
            code, shown = names[other]
            out.append(
                {
                    'lang': lang,
                    'name': name(lang),
                    'says': code,
                    'says_name': shown,
                    'forms': [i for i, _ in rows],
                    'named': n,
                    'of': len(rows),
                }
            )
    return sorted(out, key=lambda x: (-x['of'], x['lang']))


# ---- #227 (291): words the AI explains as Pidgin but leaves as English, offered on the review page with the tag hwc
_PIDGIN = re.compile(r'(?<!\w)(?:pidgin|creole)')
_PIDGIN_TERM = re.compile(r'pidg|pidj|creol')  # the word form is the English word itself ("neopidgin")
_PIDGIN_KIND = re.compile(r'(?<!\w)pidgin(?:\s+slang)?\s+(?:spelling|form|variant|pronunciation|rendering)s?(?!\w)')
_NAMED_CREOLE = re.compile(
    r'(?<!\w)(?:tok pisin|bislama|pijin|kriol|krio|gullah|patois|patwa|papiamentu?o?|sranan)(?!\w)'
)  # languages of their own
_CREOLE_CODES = {'tpi', 'bi', 'bis', 'pis', 'rop', 'jam', 'kri', 'gul', 'ht', 'hat', 'pap', 'srn'}  # their tags
PIDGIN_WHY = {
    'sentence': 'The text around one of its places names another pidgin.',
    'maybe': 'The explanation may name another pidgin.',
    'unread': 'The sentence around the word is not available.',
    'kind': 'The explanation does not clearly call the word a Pidgin spelling or form.',
}


def names_other_pidgin(text):
    """'other' when a text names another people's pidgin or creole, 'maybe' when only an ending says so ("Tahitian pidgin"), else None."""
    e = _HWC_SAID.sub(' ', _plain(text))
    return 'other' if _OTHER_CREOLE.search(e) or _NAMED_CREOLE.search(e) else 'maybe' if _UNLISTED.search(e) else None


def pidgin_left(forms, contexts=None, skip=()):
    """The word forms the AI left untagged although its explanation calls them Pidgin or creole: {index: {'clear': bool, 'why': a key of PIDGIN_WHY
    or None}}. They are suggestions only: a person gives each one its tag. Clear: the explanation calls the word a Pidgin spelling, form, variant,
    pronunciation or rendering, and neither it nor the sentence names another pidgin. Left out: the explanation names another people's, or the word
    is the English term itself. A book in which more than half of these explanations name another people's, or stand on words tagged as one (Tok Pisin),
    gets none: its Pidgin is not Hawaiʻi's. contexts: {form key: the words around its places}. skip: the indexes that have a row of their own already."""
    said = [
        (
            i,
            f,
            'other'
            if f.get('tag') and str(f.get('lang')).split('-')[0] in _CREOLE_CODES
            else names_other_pidgin(f.get('evidence')),
        )
        for i, f in enumerate(forms or [])
        if isinstance(f, dict) and not f.get('current') and _PIDGIN.search(_plain(f.get('evidence')))
    ]
    if sum(1 for *_, o in said if o == 'other') * 2 > len(said):
        return {}
    out = {}
    for i, f, other in said:
        if (
            i in skip
            or f.get('tag')
            or f.get('rule')
            or f.get('added')
            or (f.get('decided') and not f.get('suggested'))
        ):
            continue
        if other == 'other' or _PIDGIN_TERM.search(_plain(f.get('form'))):
            continue
        sent = (contexts or {}).get(f.get('key'))
        why = (
            'kind'
            if not _PIDGIN_KIND.search(_plain(f.get('evidence')))
            else 'maybe'
            if other
            else 'unread'
            if not sent
            else 'sentence'
            if names_other_pidgin(sent)
            else None
        )
        if why == 'kind' and sent and names_other_pidgin(sent):
            why = 'sentence'
        out[i] = {'clear': why is None, 'why': why}
    return out


# The English month names, and the languages that spell one of them the same way with a capital (German "November", Malay
# "September"), where the word may belong to the passage. "May" and "March" are ordinary words and are left out.
MONTHS_EN = ('January', 'February', 'April', 'June', 'July', 'August', 'September', 'October', 'November', 'December')
MONTHS_SHARED = {
    'de': {'April', 'August', 'September', 'November'},
    'nds': {'April', 'August', 'September', 'November'},
    'lb': {'August', 'September', 'November'},
    'af': {'April', 'September', 'November'},
    'nl': {'April', 'September', 'November', 'December'},
    'da': {'April', 'August', 'September', 'November', 'December'},
    'no': {'April', 'August', 'September', 'November'},
    'nb': {'April', 'August', 'September', 'November'},
    'nn': {'April', 'August', 'September', 'November'},
    'sv': {'April', 'September', 'November', 'December'},
    'id': {'April', 'September', 'November'},
    'ms': {'April', 'September', 'November'},
    'jv': {'April', 'September', 'November'},
    'su': {'April', 'September', 'November'},
    'la': {'September', 'October', 'November', 'December'},
    'sk': {'September', 'November', 'December'},
    'sl': {'April', 'September', 'November', 'December'},
    'et': {'August', 'September', 'November'},
}
_MONTH_END = re.compile(r'[”"’»」』,]\s*[”"’»」』,]*\s+(' + '|'.join(MONTHS_EN) + r')\W*$')


def english_month_end(text, lang):
    """Where a passage in another language ends when an English month name was taken in after it (#227: a note's "…negai,”
    October 3"): the length of the text to keep, or None. Only when the month has its exact English spelling, a closing
    quotation mark or a comma comes right before it, and the passage's own language doesn't spell that month the same."""
    p = re.split(r'[-_]', str(lang or ''))[0].lower()
    m = _MONTH_END.search(text or '')
    if not m or p in ('', 'en') or m.group(1) in MONTHS_SHARED.get(p, ()):
        return None
    keep = re.sub(r'[\W_]+$', '', text[: m.start()])
    return len(keep) if keep else None


def kept_value(raw, text=''):
    """The /Lang a publisher's value carried by a tag-tree element leaves after apply.py's fix_lang_values (#118, review 12,
    C): a language tag in its shortest form; a language's name as its code when its words fit (name_misfit); anything else
    as written (a name that doesn't fit, or a value that is no tag), for a person."""
    tag = norm(raw)
    if tag is None:
        code = from_name(raw)
        return code if code and not name_misfit(code, text) else str(raw)
    return shortest(tag)
