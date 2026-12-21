import pytest


@pytest.fixture
def settings():
    """Settings like a real config.local.yaml, used across the agent tests."""
    return {
        "model": "test-model",
        "llm": {"context_tokens": 2048, "temperature": 0},
        "modes": {"Work": 'node "C:\\x\\launcher.js" --mode Work', "Normal use": "node launcher.js --mode Normal",
                  "Games": "steam://open/games"},
        "apps": {"vs code": "code", "spotify": "spotify:"},
        "games": {"counter strike 2": "steam://rungameid/730", "valorant": "valorant.exe --live"},
        "sites": {"github": "https://github.com", "claude": "https://claude.ai"},
        "agent": {"log_file": "logs/actions.jsonl", "notes_folder": "teach",
                  "search_url": "https://duckduckgo.com/?q={query}",
                  "added_file": "added.local.yaml",
                  "shortcut_folders": [],    # never search the real Start menu in tests
                  "vscode_state": ""},       # ...or read the real VS Code history
    }
