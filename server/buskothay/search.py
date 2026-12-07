"""Forgiving text matching for bus and stop names.

Dhaka bus names are Bangla words written in English letters, and everyone
spells them differently: Ramjan, Romjan and Ramzan are the same company,
as are Bikolpo and Bikalpo. The search compares a
*sound key* of the words: lower case, vowels dropped, and letters that
Bangla speakers swap (z/j, v/bh/b, ph/f, w/o, q/k) folded together. It also
tolerates one wrong letter in longer words. Bangla script is matched as is.
"""

from __future__ import annotations

import re
import unicodedata

_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
_FOLDS = (
    ("ph", "f"),
    ("bh", "b"),
    ("dh", "d"),
    ("th", "t"),
    ("kh", "k"),
    ("gh", "g"),
    ("ch", "c"),
    ("sh", "s"),
    ("z", "j"),
    ("v", "b"),
    ("q", "k"),
    ("x", "ks"),
    ("w", ""),
    ("y", ""),
    ("h", ""),
)
_VOWELS = set("aeiou")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(_WORD_RE.findall(text))


def sound_key(word: str) -> str:
    """Consonant skeleton of a romanised Bangla word: 'Romjan' -> 'rmjn'."""
    w = word.casefold()
    if not w.isascii():
        return w
    for a, b in _FOLDS:
        w = w.replace(a, b)
    out = []
    for ch in w:
        if ch in _VOWELS:
            continue
        if out and out[-1] == ch and not ch.isdigit():  # 'Bikkash' and 'Bikash', but not '11' and '1'
            continue
        out.append(ch)
    return "".join(out)


def _within_one_edit(a: str, b: str) -> bool:
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la > lb:
        a, b, la, lb = b, a, lb, la
    i = j = edits = 0
    while i < la and j < lb:
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        edits += 1
        if edits > 1:
            return False
        if la == lb:
            i += 1
        j += 1
    return edits + (lb - j) + (la - i) <= 1


def match_score(query: str, text: str) -> float:
    """0 for no match, up to 1 for an exact match of the whole text."""
    q = normalize(query)
    t = normalize(text)
    if not q or not t:
        return 0.0
    if q == t:
        return 1.0
    if t.startswith(q):
        return 0.9
    if q in t:
        return 0.8
    q_words = q.split()
    t_words = t.split()
    t_keys = [sound_key(w) for w in t_words]
    total = 0.0
    for qw in q_words:
        qk = sound_key(qw)
        best = 0.0
        for tw, tk in zip(t_words, t_keys):
            if tw.startswith(qw):
                best = max(best, 0.8)
            elif len(qk) >= 3 and tk == qk:
                best = max(best, 0.75)
            elif len(qk) >= 3 and tk.startswith(qk):
                best = max(best, 0.65)
            elif len(qk) >= 4 and _within_one_edit(qk, tk):
                best = max(best, 0.55)
        if best == 0.0:
            return 0.0  # every word of the query has to match something
        total += best
    return total / len(q_words)
