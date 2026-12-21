"""Decides whether a model's reply to one command was right. Pure functions, no I/O."""


def _norm(value):
    return " ".join(str(value).lower().replace("-", " ").split())


def arg_matches(expected, actual):
    """Numbers must be equal; text matches if the actual value contains the expected text."""
    if actual is None:
        return False
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        try:
            return float(actual) == float(expected)
        except (TypeError, ValueError):
            return False
    return _norm(expected) in _norm(actual)


def call_matches(expected, call):
    if call.get("name") != expected["tool"]:
        return False
    args = call.get("arguments")
    if not isinstance(args, dict):
        return False
    return all(arg_matches(v, args.get(k)) for k, v in (expected.get("args") or {}).items())


def expected_calls(case):
    exp = case.get("expect")
    if exp in (None, "none"):
        return []
    return exp if isinstance(exp, list) else [exp]


def score_case(case, calls, content=""):
    """Returns (passed, reason). `calls` is a list of {"name", "arguments"}."""
    wanted = expected_calls(case)
    calls = calls or []

    if not wanted:
        if calls:
            return False, f"called {', '.join(c.get('name', '?') for c in calls)} but should just answer"
        need = case.get("answer_contains")
        if need and _norm(need) not in _norm(content):
            return False, f"answer missing '{need}': {content.strip()[:80]!r}"
        return True, "answered directly"

    if not calls:
        return False, f"no tool call (said: {content.strip()[:80]!r})"

    missing = [w for w in wanted if not any(call_matches(w, c) for c in calls)]
    if missing:
        got = "; ".join(f"{c.get('name')}({c.get('arguments')})" for c in calls)
        need = "; ".join(f"{w['tool']}({w.get('args') or {}})" for w in missing)
        return False, f"expected {need}, got {got}"
    return True, "ok"
