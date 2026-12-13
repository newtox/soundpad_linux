import json
import zipfile

import pytest

from soundpad_linux import backup
from soundpad_linux.categories import custom_icon_path, import_icon


def make_sounds(tmp_path):
    a = tmp_path / "src" / "a.mp3"
    b = tmp_path / "src" / "sub" / "a.mp3"
    a.parent.mkdir()
    b.parent.mkdir()
    a.write_bytes(b"A" * 3000)
    b.write_bytes(b"B" * 10)
    return [
        {"id": 1, "title": "Airhorn", "path": str(a), "orig": str(a), "category": "Memes", "duration": 2.0, "plays": 4},
        {"id": 2, "title": "Other", "path": str(b), "orig": str(b), "category": "", "duration": None, "plays": 0},
        {"id": 3, "title": "Again", "path": str(a), "orig": str(a), "category": "Memes", "duration": 2.0, "plays": 1},
        {"id": 4, "title": "Gone", "path": "/nowhere/x.wav", "orig": "/nowhere/x.wav", "category": "", "duration": 1,
         "plays": 0},
    ]


def test_round_trip(tmp_path):
    sounds = make_sounds(tmp_path)
    settings = {"vol_others": 70, "mic": "alsa_input.rode", "last_dir": "/x", "theme": "light"}
    categories = {"Memes": {"color": "#ff6b6b", "icon": "😂"}}
    out = tmp_path / "backup.zip"
    seen = []
    count, missing = backup.create_backup(out, settings, sounds, categories, lambda d, t: seen.append((d, t)))
    assert count == 2
    assert [s["title"] for s in missing] == ["Gone"]
    assert seen[-1][0] == seen[-1][1] == 3010

    data = backup.read_backup(out)
    assert data["settings"] == {"vol_others": 70, "theme": "light"}
    assert data["categories"] == categories
    items = backup.restore_files(out, data, tmp_path / "restored")
    assert [i["title"] for i in items] == ["Airhorn", "Other", "Again", "Gone"]
    assert items[0]["path"] == items[2]["path"]
    assert items[0]["path"] != items[1]["path"]
    assert open(items[0]["path"], "rb").read() == b"A" * 3000
    assert open(items[1]["path"], "rb").read() == b"B" * 10
    assert items[3]["path"] == "/nowhere/x.wav"
    assert items[0]["category"] == "Memes" and items[0]["plays"] == 4


def test_restore_twice_reuses_files(tmp_path):
    out = tmp_path / "backup.zip"
    backup.create_backup(out, {}, make_sounds(tmp_path), {})
    data = backup.read_backup(out)
    first = backup.restore_files(out, data, tmp_path / "restored")
    second = backup.restore_files(out, data, tmp_path / "restored")
    assert [i["path"] for i in first] == [i["path"] for i in second]
    assert len(list((tmp_path / "restored").iterdir())) == 2


def test_rejects_other_zip_and_unsafe_members(tmp_path):
    other = tmp_path / "other.zip"
    with zipfile.ZipFile(other, "w") as z:
        z.writestr("readme.txt", "hi")
    with pytest.raises(backup.BackupError):
        backup.read_backup(other)

    evil = tmp_path / "evil.zip"
    manifest = {"sounds": [{"title": "x", "file": "../../etc/passwd", "path": "/p"}]}
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr(backup.MANIFEST, json.dumps(manifest))
        z.writestr("../../etc/passwd", "root")
    data = backup.read_backup(evil)
    assert data["sounds"][0]["file"] is None
    items = backup.restore_files(evil, data, tmp_path / "restored")
    assert items[0]["path"] == "/p"
    assert not any((tmp_path / "restored").iterdir())


def test_cancel_leaves_no_file(tmp_path):
    out = tmp_path / "backup.zip"
    with pytest.raises(backup.Cancelled):
        backup.create_backup(out, {}, make_sounds(tmp_path), {}, cancelled=lambda: True)
    assert not out.exists()
    assert not any(p.name.endswith(".part") for p in tmp_path.iterdir())


def test_custom_icons_are_backed_up_and_restored(tmp_path):
    src = tmp_path / "logo.png"
    src.write_bytes(b"\x89PNG icon")
    icons = tmp_path / "icons"
    icon = import_icon(src, icons)
    out = tmp_path / "backup.zip"
    backup.create_backup(out, {}, make_sounds(tmp_path), {"Memes": {"icon": icon}, "Games": {"icon": "🐸"}},
                         icon_dir=icons)
    with zipfile.ZipFile(out) as z:
        assert "icons/" + custom_icon_path(icon, icons).name in z.namelist()

    data = backup.read_backup(out)
    assert data["categories"]["Memes"]["icon"] == icon
    target = tmp_path / "icons_restored"
    backup.restore_files(out, data, tmp_path / "restored", icon_dir=target)
    assert custom_icon_path(icon, target).read_bytes() == b"\x89PNG icon"
