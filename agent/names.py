"""Words and patterns for understanding names, shared by actions.py and fastpath.py.

They live here, not in actions.py, so fastpath doesn't import actions (which imports fastpath):
no import cycle.
"""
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
