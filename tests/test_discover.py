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
