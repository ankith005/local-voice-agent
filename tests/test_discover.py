from agent import discover


def make_file(path, size=10):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    return path


def test_spoken_folder_walks_real_folders(tmp_path):
    (tmp_path / "d" / "Games" / "Minecraft").mkdir(parents=True)
    (tmp_path / "c" / "Program Files" / "OBS Studio").mkdir(parents=True)
    root = lambda letter: tmp_path / letter.lower()  # noqa: E731 - stands in for D:\ etc.

    assert discover.spoken_folder("d drive games minecraft", root) == tmp_path / "d" / "Games" / "Minecraft"
    assert discover.spoken_folder("it's in D drive slash games", root) is None  # must start with the drive
    assert discover.spoken_folder("C drive program files obs studio", root) == tmp_path / "c" / "Program Files" / "OBS Studio"
    assert discover.spoken_folder("d drive games minecraf", root) == tmp_path / "d" / "Games" / "Minecraft"  # small slip
    assert discover.spoken_folder("d drive movies", root) is None
    assert discover.spoken_folder("x drive games", root) is None
    assert discover.spoken_folder(str(tmp_path / "d" / "Games")) == tmp_path / "d" / "Games"  # typed path


def test_programs_in_skips_helpers_and_ranks_by_name(tmp_path):
    game = tmp_path / "Minecraft"
    make_file(game / "uninstall.exe", 9000)
    make_file(game / "CrashReporter.exe", 9000)
    make_file(game / "runtime" / "java.exe", 5000)
    make_file(game / "MinecraftLauncher.exe", 3000)
    make_file(game / "readme.txt")
    found = discover.programs_in(game, "minecraft")
    assert [p.name for p in found] == ["MinecraftLauncher.exe", "java.exe"]


def test_find_shortcuts(tmp_path):
    start = tmp_path / "Start Menu"
    make_file(start / "OBS Studio" / "OBS Studio (64bit).lnk")
    make_file(start / "OBS Studio" / "Uninstall OBS Studio.lnk")
    make_file(start / "Steam" / "Counter-Strike 2.url")
    make_file(start / "Notepad++.lnk")
    assert [name for name, _ in discover.find_shortcuts("obs studio", [start])] == ["OBS Studio (64bit)"]
    assert [name for name, _ in discover.find_shortcuts("counter strike", [start])] == ["Counter-Strike 2"]
    assert discover.find_shortcuts("minecraft", [start]) == []


def test_clean_location_understands_natural_answers():
    c = discover.clean_location
    assert c("search in P:") == "P:\\"
    assert c("P:") == "P:\\"                      # bare P: would mean "current folder on P" to Windows
    assert c("it's in p drive") == "P:\\"
    assert c("in my P: drive") == "P:\\"
    assert c('look inside "P:\\Personal project"') == "P:\\Personal project"
    assert c("C:\\Games") == "C:\\Games"
    assert c("ui-console") == "ui-console"          # a name stays a name
    assert c("p drive personal project") == "p drive personal project"   # for spoken_folder


def test_spoken_folder_with_drive_word_after_colon(tmp_path):
    (tmp_path / "p" / "Personal project").mkdir(parents=True)
    root = lambda letter: tmp_path / letter.lower()  # noqa: E731
    assert discover.spoken_folder("P: drive personal project", root) == tmp_path / "p" / "Personal project"


def test_similarity_is_strict_with_short_names():
    assert discover.similarity("rc", "search backend") < 0.5
    assert discover.similarity("counter strike", "Counter-Strike 2") >= 0.85
    assert discover.similarity("code", "vs code") >= 0.85


def test_parse_search(tmp_path):
    assert discover.parse_search("search backend") == ("backend", None)
    assert discover.parse_search("find ui-console in P:") == ("ui-console", "P:")
    assert discover.parse_search("look for my app on d drive") == ("my app", "d drive")
    assert discover.parse_search(f"search {tmp_path}") == (None, str(tmp_path))
    assert discover.parse_search("ui-console") is None


def test_spoken_drive_answers():
    from agent.discover import clean_location
    for said in ("Go with P.", "P drive.", "use P", "okay, P:", "let's try P"):
        assert clean_location(said) == "P:\\", said
