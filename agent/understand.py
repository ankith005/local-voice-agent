"""Turning short answers into choices: "yes", "nope", "number three", "the backend one".
Used by the typed interface now and the voice interface in phase 2."""
import re

YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "correct", "right", "please", "go", "ahead",
       "do", "affirmative", "absolutely", "definitely", "y"}
NO = {"no", "nope", "nah", "don't", "dont", "not", "cancel", "stop", "never", "negative", "skip", "n"}

NUMBER_WORDS = {
    "one": 1, "first": 1, "two": 2, "second": 2, "to": 2, "too": 2, "three": 3, "third": 3,
    "four": 4, "fourth": 4, "for": 4, "five": 5, "fifth": 5, "six": 6, "sixth": 6,
    "seven": 7, "seventh": 7, "eight": 8, "eighth": 8, "nine": 9, "ninth": 9, "ten": 10, "tenth": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "last": -1,
}


class Cancelled(Exception):
    """The user said "leave it" / "cancel" to a question: stop the whole task, not just this step."""


# "leave it", "cancel", "never mind", "forget it", "no, stop", "skip this"
CANCEL = re.compile(r"^\W*(?:no\W+)?(?:just\s+)?(?:stop|cancel|cancer|kansan|kansas|cancelled|can ?sell|never ?mind|forget(?: about)? it|leave it|skip (?:it|this)|"
                    r"abort|not now|no thanks|don'?t bother|drop it|exit|quit this)(?:\s+(?:it|that|this|please|now))*\W*$",
                    re.I)
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
            "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "last": -1}


CANCEL_AT_END = re.compile(r"\b(?:leave it|forget it|forget about it|never ?mind|cancel(?: it| that| this)?|"
                           r"stop it|skip it|drop it)\W*$", re.I)


def is_cancel(text):
    """'leave it', 'cancel', and short sentences that end that way ("Don't search, leave it.")."""
    text = str(text or "")
    return bool(CANCEL.match(text)) or (len(text.split()) <= 7 and bool(CANCEL_AT_END.search(text)))


def _words(text):
    return re.findall(r"[a-z0-9']+", str(text).lower())


def yes_or_no(text):
    """True for yes, False for no, None if unclear. The first one said counts: "Yes, but it's
    2026, not 24" is a yes; "No, don't" and "not now" are no. A 'please' only counts alone."""
    words = _words(text)
    for word in words:
        if word in NO:
            return False
        if word in YES and word not in {"please", "do", "go", "right"}:
            return True
    return True if set(words) & {"please", "do", "go", "right"} and not set(words) & NO else None


def _index(n, count):
    if n == -1:
        return count - 1 if count else None
    return n - 1 if 1 <= n <= count else None


def number_in(text, count):
    """'3', 'number three', 'the third one', 'the 7th one', 'last' -> index (0-based), or None.
    Ordinals ('7th', 'seventh') win over the 'one' in 'the 7th one'."""
    words = _words(text)
    for word in words:                                       # 1. ordinals: "7th", "seventh"
        m = re.fullmatch(r"(\d+)(?:st|nd|rd|th)", word)
        if m or word in ORDINALS:
            index = _index(int(m.group(1)) if m else ORDINALS[word], count)
            if index is not None:
                return index
    for i, word in enumerate(words):                         # 2. plain numbers
        if word == "one" and len(words) > 2 and not (i and words[i - 1] in {"number", "option", "just"}):
            continue                                         # "the one on the P drive" isn't number 1
        if word.isdigit():
            n = int(word)
        elif word in NUMBER_WORDS:
            # "to"/"too"/"for" are only numbers when they stand alone or after "number"
            if word in {"to", "too", "for"} and not (len(words) == 1 or (i and words[i - 1] in {"number", "option"})):
                continue
            n = NUMBER_WORDS[word]
        else:
            continue
        index = _index(n, count)
        if index is not None:
            return index
    return None


def pick_by_words(answer, options):
    """'run terminal here' -> '🖥 Open a terminal here'; 'src' -> 'src\\'. None if unclear."""
    def words(text):   # "console." -> "console" (speech adds full stops), "backend.zip" stays
        return {w for w in re.findall(r"[a-z0-9]+(?:\.[a-z0-9]+)*", str(text).lower()) if len(w) >= 2} - {
            "the", "a", "in", "it", "this", "one", "number", "option", "open", "go", "select", "choose", "pick",
            "folder", "please", "on", "here", "there", "do", "and", "then", "now", "can", "you", "me", "to",
            "for", "with", "is", "be", "just", "my"}
    wanted = words(answer)

    def score(option):          # matched words first; ties go to the option your words cover most of
        have = words(option)
        hits = len(wanted & have)
        return hits + (0.5 * hits / len(have) if have else 0)
    scores = [score(option) for option in options]
    best = max(scores, default=0)
    return scores.index(best) if best >= 1 and scores.count(best) == 1 else None


def choice_in(text, options):
    """A spoken or typed answer to a numbered list -> index, or None if unclear.
    Names first ("the backend one" is backend, not option 1), then numbers."""
    index = pick_by_words(text, options)
    return index if index is not None else number_in(text, len(options))
