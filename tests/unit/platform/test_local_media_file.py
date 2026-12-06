"""No-follow opening of a media file after path validation."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from dodaios.platform.local_media_file import open_local_media_file


def test_opens_a_regular_file(tmp_path: Path) -> None:
    target = tmp_path / "photo.png"
    target.write_bytes(b"safe media")
    with open_local_media_file(target) as source:
        assert source.read() == b"safe media"


def test_refuses_a_linked_parent(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "photo.png").write_bytes(b"private media")
    link = tmp_path / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("directory symlinks are unavailable on this host")
    with pytest.raises(OSError):
        open_local_media_file(link / "photo.png")


@pytest.mark.skipif(os.name != "nt", reason="Windows namespace only")
def test_refuses_a_network_share_before_opening() -> None:
    with pytest.raises(OSError, match="network drive"):
        open_local_media_file(Path(r"\\server\share\photo.png"))
