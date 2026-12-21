from agent.permissions import Permissions


def test_asks_once_and_remembers(tmp_path):
    asked = []
    store = tmp_path / "permissions.local.yaml"
    projects = tmp_path / "projects"
    projects.mkdir()
    perms = Permissions(store, confirm=lambda q: (asked.append(q), True)[1])

    assert perms.request(projects, "to look for your code")
    assert asked == [f"May I look inside {projects}? (to look for your code) Nothing leaves this PC."]
    assert perms.request(projects / "app" / "package.json", "x")   # inside an allowed folder: no new question
    assert len(asked) == 1

    again = Permissions(store)                                        # a new session reads the saved list
    assert again.is_allowed(projects / "app") and not again.is_allowed(tmp_path / "other")
    assert again.roots() == [projects]


def test_refused_folder_then_only_named_files(tmp_path):
    folder = tmp_path / "app"
    folder.mkdir()
    perms = Permissions(tmp_path / "p.yaml", confirm=lambda q: False, ask=lambda q: "package.json, .git, ../secrets.txt")
    readable = perms.request_folder_or_files(folder, "to see how it starts")
    assert readable(folder / "package.json") and readable(folder / ".git" / "config")
    assert not readable(folder / "src" / "main.js")
    assert not readable(tmp_path / "secrets.txt")                     # outside the folder: never granted


def test_typed_paths_and_dry_runs_are_not_saved(tmp_path):
    store = tmp_path / "p.yaml"
    perms = Permissions(store, confirm=lambda q: True, remember=False)
    perms.allow_for_now(tmp_path / "typed")
    perms.request(tmp_path / "asked", "x")
    assert perms.is_allowed(tmp_path / "typed" / "a") and perms.is_allowed(tmp_path / "asked")
    assert not store.exists()


def test_similar_names_are_not_confused(tmp_path):
    perms = Permissions(tmp_path / "p.yaml", confirm=lambda q: True)
    perms.grant(tmp_path / "work")
    assert not perms.is_allowed(tmp_path / "work-private")
