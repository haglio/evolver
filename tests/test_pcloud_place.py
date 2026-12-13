from __future__ import annotations

import _winapi
import sqlite3
from pathlib import Path

import pytest

from tasks import pcloud_place
from tasks.pcloud_place import Upload

TOP = 0


class CloudList:
    def __init__(self, tmp: Path):
        self.drive = tmp / "drive"
        self.drive.mkdir()
        self.database = tmp / "data.db"
        with sqlite3.connect(self.database) as db:
            db.executescript("""
                create table folder (id integer primary key, parentfolderid integer, name text);
                create table file (id integer primary key, parentfolderid integer, name text, size integer);
            """)
            db.execute("insert into folder values (?, ?, '')", (TOP, TOP))
        self._next = 100

    def place(self) -> pcloud_place.Place:
        return pcloud_place.Place(self.database, self.drive)

    def written(self, relative: str, size: int) -> Path:
        path = self.drive / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        return path

    def uploaded(self, relative: str, size: int) -> None:
        *folders, name = Path(relative).parts
        parent = TOP
        with sqlite3.connect(self.database) as db:
            for folder in folders:
                found = db.execute("select id from folder where parentfolderid = ? and name = ?",
                                   (parent, folder)).fetchone()
                if found is None:
                    self._next += 1
                    db.execute("insert into folder values (?, ?, ?)", (self._next, parent, folder))
                    found = (self._next,)
                parent = found[0]
            self._next += 1
            db.execute("insert into file values (?, ?, ?, ?)", (self._next, parent, name, size))


@pytest.fixture
def cloud(tmp_path):
    return CloudList(tmp_path)


def test_a_file_the_cloud_lists_at_its_full_size_is_listed(cloud):
    video = cloud.written("videos/processed/scene one_apo8_iris2.mp4", 5)
    cloud.uploaded("videos/processed/scene one_apo8_iris2.mp4", 5)

    assert cloud.place().upload_of(video) is Upload.LISTED


def test_the_upload_of_a_file_the_cloud_does_not_list_yet_is_unfinished(cloud):
    cloud.uploaded("videos/processed/scene two_apo8_iris2.mp4", 5)
    video = cloud.written("videos/processed/scene one_apo8_iris2.mp4", 5)

    assert cloud.place().upload_of(video) is Upload.UNFINISHED


def test_the_upload_of_a_file_the_cloud_lists_shorter_than_it_is_here_is_unfinished(cloud):
    video = cloud.written("videos/processed/scene one_apo8_iris2.mp4", 5)
    cloud.uploaded("videos/processed/scene one_apo8_iris2.mp4", 2)

    assert cloud.place().upload_of(video) is Upload.UNFINISHED


def test_a_file_kept_off_pclouds_drive_is_not_pclouds(cloud, tmp_path):
    elsewhere = tmp_path / "elsewhere" / "scene one_apo8_iris2.mp4"
    elsewhere.parent.mkdir()
    elsewhere.write_bytes(b"x")

    assert cloud.place().upload_of(elsewhere) is Upload.NOT_PCLOUDS


def test_a_file_reached_through_a_folder_that_leads_onto_the_drive_is_looked_for_on_the_drive(cloud, tmp_path):
    video = cloud.written("videos/processed/scene one_apo8_iris2.mp4", 5)
    library = tmp_path / "library"
    library.mkdir()
    _winapi.CreateJunction(str(cloud.drive / "videos"), str(library / "videos"))

    assert cloud.place().upload_of(library / "videos" / "processed" / video.name) is Upload.UNFINISHED
