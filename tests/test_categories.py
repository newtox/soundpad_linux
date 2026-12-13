import pytest

from soundpad_linux.categories import (
    DEFAULT_ICON,
    PALETTE,
    Categories,
    custom_icon_path,
    default_color,
    import_icon,
    is_custom_icon,
)


def sounds():
    return [
        {"id": 1, "category": "Memes"},
        {"id": 2, "category": "Memes"},
        {"id": 3, "category": ""},
        {"id": 4, "category": "Games"},
    ]


def test_default_color_is_stable():
    assert default_color("Memes") == default_color("Memes")
    assert default_color("Memes") in PALETTE


def test_defaults_and_custom_meta():
    c = Categories({"Memes": {"color": "#123456", "icon": "🐸"}})
    assert c.color("Memes") == "#123456"
    assert c.icon("Memes") == "🐸"
    assert c.color("Games") == default_color("Games")
    assert c.icon("Games") == DEFAULT_ICON


def test_names_include_empty_categories():
    c = Categories({"Empty": {}})
    assert c.names(sounds()) == ["Empty", "Games", "Memes"]


def test_rename_moves_meta_and_sounds():
    data = sounds()
    c = Categories({"Memes": {"icon": "😂"}})
    c.rename("Memes", "Funny", data)
    assert c.icon("Funny") == "😂"
    assert "Memes" not in c.data
    assert [s["category"] for s in data] == ["Funny", "Funny", "", "Games"]


def test_delete_clears_sounds():
    data = sounds()
    c = Categories({"Memes": {"icon": "😂"}})
    c.delete("Memes", data)
    assert "Memes" not in c.data
    assert [s["category"] for s in data] == ["", "", "", "Games"]


def test_import_icon_copies_once_and_resolves(tmp_path):
    src = tmp_path / "Logo.PNG"
    src.write_bytes(b"\x89PNG fake")
    icons = tmp_path / "icons"
    icon = import_icon(src, icons)
    assert is_custom_icon(icon)
    assert import_icon(src, icons) == icon
    assert custom_icon_path(icon, icons).read_bytes() == b"\x89PNG fake"
    assert custom_icon_path(icon, icons).suffix == ".png"
    assert len(list(icons.iterdir())) == 1
    assert not is_custom_icon("🐸")
    assert custom_icon_path("🐸", icons) is None


def test_import_icon_rejects_other_files(tmp_path):
    src = tmp_path / "sound.mp3"
    src.write_bytes(b"x")
    with pytest.raises(ValueError):
        import_icon(src, tmp_path / "icons")


def test_custom_icon_path_stays_in_icon_dir(tmp_path):
    assert custom_icon_path("file:../../etc/passwd", tmp_path) == tmp_path / "passwd"
