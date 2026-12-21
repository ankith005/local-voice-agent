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


def _words(text):
    return re.findall(r"[a-z0-9']+", str(text).lower())


def yes_or_no(text):
    """True for yes, False for no, None if unclear. 'No, don't' wins over a stray 'please'."""
    words = set(_words(text))
    if words & NO:
        return False
    if words & YES:
        return True
    return None


def number_in(text, count):
    """'3', 'number three', 'the third one', 'last' -> index (0-based), or None."""
    words = _words(text)
    for i, word in enumerate(words):
        if word.isdigit():
            n = int(word)
        elif word in NUMBER_WORDS:
            # "to"/"too"/"for" are only numbers when they stand alone or after "number"
            if word in {"to", "too", "for"} and not (len(words) == 1 or (i and words[i - 1] in {"number", "option"})):
                continue
            n = NUMBER_WORDS[word]
        else:
            continue
        if n == -1:
            return count - 1 if count else None
        if 1 <= n <= count:
            return n - 1
    return None


def pick_by_words(answer, options):
    """'run terminal here' -> '🖥 Open a terminal here'; 'src' -> 'src\\'. None if unclear."""
    def words(text):
        return {w for w in re.findall(r"[a-z0-9.]+", str(text).lower()) if len(w) >= 2} - {
            "the", "a", "in", "it", "this", "one", "number", "option"}
    wanted = words(answer)
    scores = [len(wanted & words(option)) for option in options]
    best = max(scores, default=0)
    return scores.index(best) if best and scores.count(best) == 1 else None


def choice_in(text, options):
    """A spoken or typed answer to a numbered list -> index, or None if unclear.
    Names first ("the backend one" is backend, not option 1), then numbers."""
    index = pick_by_words(text, options)
    return index if index is not None else number_in(text, len(options))
