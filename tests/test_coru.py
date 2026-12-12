import pytest
from demo import coru


def test_untrusted_archive_never_writes(tmp_path):
    with pytest.raises(ValueError, match="Unexpected"):
        coru.prepare(b"wrong revision", tmp_path)
    assert not list(tmp_path.iterdir())


def test_coru_geometry():
    assert len({c[1] for c in coru.CASES}) == 4
    for _, _, offset, length, (w, h), regions, (left, t, r, b), _ in coru.CASES:
        assert 0 < offset < offset + length <= coru.SIZE
        assert any(
            0 <= x <= left < r <= xx <= w and 0 <= y <= t < b <= yy <= h
            for x, y, xx, yy in regions
        )


def test_local_cache_no_network(tmp_path, monkeypatch):
    for case in coru.CASES:
        for ext in [".jpg", ".png"]:
            (tmp_path / (case[1] + ext)).touch()
    monkeypatch.setattr(coru, "download", lambda: pytest.fail("Unexpected download"))
    assert len(coru.samples(tmp_path)) == 4
