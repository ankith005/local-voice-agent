"""Words and patterns for understanding names, shared by actions.py, fastpath.py and routines.py.

They live here, not in actions.py, so fastpath and routines don't import actions (which imports
them): no import cycle.
"""
import difflib
import re

FILLER = {"the", "a", "an", "app", "application", "game", "website", "site", "my", "please"}
SPECIAL_FOLDERS = {"downloads": "Downloads", "documents": "Documents", "docs": "Documents", "desktop": "Desktop",
                   "pictures": "Pictures", "photos": "Pictures", "videos": "Videos", "music": "Music"}
WEB_ADDRESS = re.compile(r"(https?://)?[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?")


def normalize(text):
    text = str(text).lower().replace(" dot ", ".")
    text = re.sub(r"[^a-z0-9.:/ ]+", " ", text)
    text = re.sub(r"\.(?![a-z0-9])|(?<![a-z0-9])\.", " ", text)  # keep dots only inside words (claude.ai)
    words = [w for w in text.split() if w not in FILLER]
    return " ".join(words)


def lookup(name, table):
    """The key in `table` that best matches a spoken name, or None.
    Exact first, then one containing the other ("counter strike" ~ "counter strike 2"),
    then a close spelling ("spotfy" ~ "spotify")."""
    wanted = normalize(name)
    if not wanted:
        return None
    keys = {normalize(k): k for k in table}
    if wanted in keys:
        return keys[wanted]
    if len(wanted) >= 3:
        for norm_key, key in keys.items():
            if wanted in norm_key or (len(norm_key) >= 3 and norm_key in wanted):
                return key
    close = difflib.get_close_matches(wanted, list(keys), n=1, cutoff=0.75)
    return keys[close[0]] if close else None
