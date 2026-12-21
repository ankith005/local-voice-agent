from bench.scoring import arg_matches, score_case


def call(name, **args):
    return {"name": name, "arguments": args}


def test_text_args_match_case_insensitively_and_by_containment():
    assert arg_matches("work", "Work")
    assert arg_matches("normal", "Normal use")
    assert arg_matches("counter", "Counter-Strike 2")
    assert not arg_matches("valorant", "Counter-Strike 2")
    assert not arg_matches("x", None)


def test_numbers_must_be_equal_even_if_sent_as_text():
    assert arg_matches(10, "10")
    assert arg_matches(10, 10.0)
    assert not arg_matches(10, "ten")
    assert not arg_matches(25, 15)


def test_single_tool_case():
    case = {"say": "open spotify", "expect": {"tool": "open_app", "args": {"app": "spotify"}}}
    assert score_case(case, [call("open_app", app="Spotify")])[0]
    assert not score_case(case, [call("open_website", site="spotify")])[0]
    assert not score_case(case, [], "Sure, opening Spotify!")[0]


def test_malformed_arguments_fail():
    case = {"say": "open spotify", "expect": {"tool": "open_app", "args": {"app": "spotify"}}}
    assert not score_case(case, [{"name": "open_app", "arguments": "spotify"}])[0]


def test_two_tool_case_needs_both():
    case = {"say": "start work and open claude", "expect": [
        {"tool": "run_mode", "args": {"mode": "work"}},
        {"tool": "open_website", "args": {"site": "claude"}},
    ]}
    both = [call("run_mode", mode="Work"), call("open_website", site="https://claude.ai")]
    assert score_case(case, both)[0]
    assert not score_case(case, both[:1])[0]


def test_answer_only_cases():
    case = {"say": "what is 15 times 12", "expect": "none", "answer_contains": "180"}
    assert score_case(case, [], "15 times 12 is 180.")[0]
    assert not score_case(case, [], "It's 170.")[0]
    assert not score_case(case, [call("web_search", query="15*12")], "")[0]
    assert score_case({"say": "hi", "expect": "none"}, [], "Hi!")[0]
