"""How a name may sound, for the wake word: "Dudo" -> D UW1 D OW1, D UW1 D UW1, ...

Any name works, in English letters or Hindi script. Each written sound gets the ways the detector really hears it,
including Indian accents, where "hey" sounds like "hee", t and r come close to d, and k to g. Symbols are ARPAbet.
"""
import itertools
import re
import unicodedata

HEY = ("HH EY1", "HH IY1")
VOWELS = {
    "aa": ("AA1", "AH0"), "ai": ("AY1", "EY1"), "ay": ("EY1", "AY1"), "au": ("AO1", "AW1"), "aw": ("AO1",), "ea": ("IY1",),
    "ee": ("IY1", "IH1"), "ei": ("EY1",), "ey": ("EY1", "IY1"), "ie": ("IY1",), "oa": ("OW1",), "oi": ("OY1",),
    "oo": ("UW1", "UW0"), "ou": ("UW1", "AW1"), "oy": ("OY1",), "a": ("AA1", "AH0", "AH1"), "e": ("EH1", "EY1", "IY1"),
    "i": ("IY1", "IH1", "AH0"), "o": ("OW1", "OW0", "AO1"), "u": ("UW1", "UW0"), "y": ("IY1", "AY1"),
}
ENDINGS = {"a": ("AH0", "AA1", "ER0"), "aa": ("AH0", "AA1", "ER0"), "o": ("OW1", "UW1", "OW0", "AO1"), "e": ("IY1", "EY1")}
CONSONANTS = {
    "tch": "CH", "chh": "CH", "ch": "CH", "sh": "SH", "ph": "F", "th": "T", "dh": "D", "bh": "B", "gh": "G", "kh": "K",
    "jh": "JH", "ng": "NG G", "ck": "K", "qu": "K W", "x": "K S", "b": "B", "c": "K", "d": "D", "f": "F", "g": "G", "h": "HH",
    "j": "JH", "k": "K", "l": "L", "m": "M", "n": "N", "p": "P", "q": "K", "r": "R", "s": "S", "t": "T", "v": "V", "w": "W",
    "z": "Z",
}
UNITS = sorted([*VOWELS, *CONSONANTS], key=len, reverse=True)
HINDI = {"ii": "ee", "uu": "oo", "anusvara": "n", "candrabindu": "n", "visarga": "", "nukta": "", "virama": ""}


def latin(word):
    """English letters for a word; Hindi script is spelled out, anything else is dropped."""
    out, hindi = "", False
    for c in unicodedata.normalize("NFD", word.lower()):
        name = unicodedata.name(c, "")
        if "a" <= c <= "z":
            out += c
        elif name.startswith("DEVANAGARI"):
            hindi = True
            sound = name.split()[-1].lower()
            if ("VOWEL SIGN" in name or "VIRAMA" in name) and out.endswith("a"):
                out = out[:-1]  # it replaces the "a" every Hindi consonant carries
            out += HINDI.get(sound, sound)
    return re.sub(r"(?<=[a-z]{2}[^aeiou])a$", "", out) if hindi else out


def variants(word, known=(), most=60):
    """The likeliest ways to hear one word, best first. known are its dictionary pronunciations."""
    word, parts, i = latin(word), [], 0
    while i < len(word):
        unit = next(u for u in UNITS if word.startswith(u, i))
        i += len(unit)
        last = i == len(word)
        if unit == "y" and not last and word[i] in "aeiou":
            parts.append(("Y",))
        elif unit in VOWELS:
            parts.append(ENDINGS.get(unit, VOWELS[unit]) if last and parts else VOWELS[unit])
        else:
            sound = CONSONANTS[unit]
            if parts and parts[-1][0] == sound:
                continue  # a doubled letter
            between = parts and parts[-1][0][-1].isdigit() and not last
            soft = {"T": "D", "K": "G", "R": "D" if between else ""}.get(sound)
            parts.append((sound, soft) if soft else (sound,))
    if len(parts) < 2 or not any(p[0][-1].isdigit() for p in parts):
        return list(known)  # "x1" or "B" cannot be told from noise
    ranked = sorted(itertools.islice(itertools.product(*[list(enumerate(p)) for p in parts]), 5000),
                    key=lambda way: sum(rank for rank, _ in way))
    return list(dict.fromkeys([*known, *(" ".join(sound for _, sound in way) for way in ranked[:most])]))


def phrases(name, dictionary=None, most=60):
    """"Hey" and the name, in every way worth listening for. Empty if the name has no usable letters."""
    ways = [""]
    for word in name.split():
        heard = variants(word, (dictionary or {}).get(latin(word).upper(), ()), most)
        ways = [f"{a} {b}".strip() for a in ways[:12] for b in heard[:max(6, most // len(ways))]] if heard else ways
    return [f"{hey} {way}" for hey in HEY for way in ways[:most]] if ways != [""] else []
