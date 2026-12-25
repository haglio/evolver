from __future__ import annotations

from tasks import local_copy


def test_the_copy_is_made_under_the_folders_it_names(tmp_path):
    video = tmp_path / "library" / "a.mp4"
    video.parent.mkdir()
    video.write_bytes(b"a video")
    copy = tmp_path / "copies" / "lagoon" / "a.mp4"

    assert local_copy.main([str(video), str(copy)]) == 0

    assert copy.read_bytes() == b"a video"
    assert video.exists()
