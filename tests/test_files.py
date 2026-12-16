import pytest

from soundpad_linux.files import rename_file, rename_target, safe_filename


@pytest.mark.parametrize(
    ("name", "expected"),
    [("bruh", "bruh"), ("AC/DC", "AC_DC"), ("a:b?", "a_b_"), ("  .hidden. ", "hidden"), ("", ""), ("...", "")],
)
def test_safe_filename(name, expected):
    assert safe_filename(name) == expected


def test_rename_target(tmp_path):
    path = tmp_path / "Recording 1.mp3"
    assert rename_target(path, "Monte lacht") == tmp_path / "Monte lacht.mp3"
    assert rename_target(path, "Mr. Bean") == tmp_path / "Mr. Bean.mp3"
    assert rename_target(path, "Recording 1") is None
    assert rename_target(path, "///") == tmp_path / "___.mp3"
    assert rename_target(path, " ") is None


def test_rename_file(tmp_path):
    path = tmp_path / "old.mp3"
    path.write_bytes(b"x")
    target = rename_file(path, "new name")
    assert target == tmp_path / "new name.mp3"
    assert target.read_bytes() == b"x"
    assert not path.exists()


def test_rename_file_keeps_existing_file(tmp_path):
    path = tmp_path / "old.mp3"
    path.write_bytes(b"x")
    (tmp_path / "taken.mp3").write_bytes(b"y")
    with pytest.raises(FileExistsError):
        rename_file(path, "taken")
    assert path.read_bytes() == b"x"
    assert (tmp_path / "taken.mp3").read_bytes() == b"y"


def test_rename_file_missing_or_unchanged(tmp_path):
    assert rename_file(tmp_path / "gone.mp3", "new") is None
    path = tmp_path / "same.mp3"
    path.write_bytes(b"x")
    assert rename_file(path, "same") is None


def test_rename_file_case_only(tmp_path):
    path = tmp_path / "bruh.mp3"
    path.write_bytes(b"x")
    assert rename_file(path, "Bruh") == tmp_path / "Bruh.mp3"
    assert (tmp_path / "Bruh.mp3").read_bytes() == b"x"


def test_move_to_trash_home(tmp_path, monkeypatch):
    from datetime import datetime

    from soundpad_linux.files import move_to_trash

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    folder = tmp_path / "Sounds" / "Memes"
    folder.mkdir(parents=True)
    first = folder / "bruh moment.mp3"
    first.write_bytes(b"1")
    trashed = move_to_trash(first, now=datetime(2026, 12, 16, 2, 30))
    trash = tmp_path / "data" / "Trash"
    assert trashed == trash / "files" / "bruh moment.mp3"
    assert trashed.read_bytes() == b"1"
    assert not first.exists()
    info = (trash / "info" / "bruh moment.mp3.trashinfo").read_text()
    assert info == f"[Trash Info]\nPath={str(first).replace(' ', '%20')}\nDeletionDate=2026-12-16T02:30:00\n"

    first.write_bytes(b"2")
    second = move_to_trash(first)
    assert second == trash / "files" / "bruh moment.2.mp3"
    assert (trash / "info" / "bruh moment.2.mp3.trashinfo").is_file()


def test_move_to_trash_other_device_uses_topdir(tmp_path, monkeypatch):
    from soundpad_linux import files

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    top = tmp_path / "drive"
    sounds = top / "Sounds"
    sounds.mkdir(parents=True)
    path = sounds / "a.mp3"
    path.write_bytes(b"x")
    real_stat = files.os.stat

    class Fake:
        def __init__(self, st, dev):
            self._st, self.st_dev = st, dev

        def __getattr__(self, name):
            return getattr(self._st, name)

    def fake_stat(p, *a, **k):
        st = real_stat(p, *a, **k)
        return Fake(st, 999) if str(p).startswith(str(top)) else st

    monkeypatch.setattr(files.os, "stat", fake_stat)
    monkeypatch.setattr(files, "mount_point", lambda p: top)
    trashed = files.move_to_trash(path)
    trash = top / f".Trash-{files.os.getuid()}"
    assert trashed == trash / "files" / "a.mp3"
    assert (trash / "info" / "a.mp3.trashinfo").read_text().splitlines()[1] == "Path=Sounds/a.mp3"
