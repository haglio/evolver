from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from util import library_reorganization
from util.library_reorganization import Left, Move


def _file(path: Path, holds: bytes = b"made up") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(holds)
    return path


def _move(source: Path, home: Path) -> Move:
    return Move(source, home, "videos", size=source.stat().st_size)


def test_carrying_out_a_plan_puts_each_file_in_its_home(tmp_path):
    video = _file(tmp_path / "as it was/video one.mp4")
    home = tmp_path / "items/originals/video one.mp4"
    plan = library_reorganization.planned([_move(video, home)])

    library_reorganization.carry_out(plan)

    assert home.read_bytes() == b"made up"
    assert not video.exists()


def test_two_files_that_want_one_home_both_stay_where_they_are(tmp_path):
    first = _file(tmp_path / "as it was/one folder/video one.mp4", b"first")
    second = _file(tmp_path / "as it was/another folder/video one.mp4", b"second")
    alone = _file(tmp_path / "as it was/video two.mp4")
    home = tmp_path / "items/originals/video one.mp4"

    plan = library_reorganization.planned([_move(first, home), _move(second, home),
                                 _move(alone, tmp_path / "items/originals/video two.mp4")])
    library_reorganization.carry_out(plan)

    assert [left.path for left in plan.left] == [first, second]
    assert {left.why for left in plan.left} == {library_reorganization.TWO_WANT_ONE_HOME}
    assert (first.read_bytes(), second.read_bytes()) == (b"first", b"second")
    assert (home.exists(), alone.exists()) == (False, False)


def test_a_move_stopped_partway_is_finished_by_carrying_the_same_plan_out_again(tmp_path):
    videos = [_file(tmp_path / f"as it was/video {number}.mp4") for number in (1, 2, 3)]
    plan = library_reorganization.planned(_move(video, tmp_path / "items" / video.name) for video in videos)
    renamed = []

    def renames_once_then_is_stopped(source: Path, home: Path) -> None:
        if renamed:
            raise KeyboardInterrupt
        renamed.append(source)
        source.rename(home)

    with pytest.raises(KeyboardInterrupt):
        library_reorganization.carry_out(plan, rename=renames_once_then_is_stopped)
    library_reorganization.carry_out(plan)

    assert sorted(home.name for home in (tmp_path / "items").iterdir()) == [video.name for video in videos]
    assert not any(video.exists() for video in videos)


def test_a_file_that_turned_up_in_a_home_since_the_plan_is_never_written_over(tmp_path):
    video = _file(tmp_path / "as it was/video one.mp4", b"the one to move")
    home = tmp_path / "items/video one.mp4"
    plan = library_reorganization.planned([_move(video, home)])
    _file(home, b"turned up since")

    with pytest.raises(library_reorganization.HomeIsTaken):
        library_reorganization.carry_out(plan)

    assert video.read_bytes() == b"the one to move"
    assert home.read_bytes() == b"turned up since"


def test_the_proof_names_every_planned_file_that_is_not_in_its_home_whole(tmp_path):
    arrived, cut_short, never_moved, vanished = (
        _file(tmp_path / "as it was" / name, b"all of it") for name in ("one.mp4", "two.mp4", "three.mp4", "four.mp4"))
    plan = library_reorganization.planned(_move(video, tmp_path / "items" / video.name) for video in (
        arrived, cut_short, never_moved, vanished))
    library_reorganization.carry_out(library_reorganization.planned(plan.moves[:2]))
    (tmp_path / "items/two.mp4").write_bytes(b"half")
    vanished.unlink()

    assert library_reorganization.unproved(plan) == [
        Left(tmp_path / "items/two.mp4", library_reorganization.NOT_THE_SIZE_IT_WAS),
        Left(tmp_path / "items/three.mp4", library_reorganization.NOT_IN_ITS_HOME),
        Left(tmp_path / "items/four.mp4", library_reorganization.NOT_IN_ITS_HOME),
    ]


def test_a_plan_kept_in_a_file_is_read_back_as_it_was(tmp_path):
    kept, unreadable = (_file(tmp_path / "as it was" / name) for name in ("one.mp4", "two.mp4"))
    plan = library_reorganization.planned([_move(kept, tmp_path / "items/one.mp4")],
                                [Left(unreadable, "made-up reason")])

    library_reorganization.keep(plan, tmp_path / "outside the library/plan.json")

    assert library_reorganization.kept(tmp_path / "outside the library/plan.json") == plan


def test_a_plan_is_told_in_counts_of_each_kind_moved_and_each_reason_left(tmp_path):
    files = [_file(tmp_path / "as it was" / name) for name in ("one.mp4", "two.mp4", "one.json", "odd.txt")]
    plan = library_reorganization.planned(
        [Move(files[0], tmp_path / "items/one.mp4", "videos", 7), Move(files[1], tmp_path / "items/two.mp4", "videos", 7),
         Move(files[2], tmp_path / "metadata/one.json", "records", 7)],
        [Left(files[3], "made-up reason")])

    assert replace(plan, ties=("by its id", "not at all", "by its id")).counts() == {
        "to move": {"videos": 2, "records": 1}, "cuts tied to the video they were cut from": {"by its id": 2,
                                                                                            "not at all": 1},
        "spare copies to delete": {}, "marks to write into records": {}, "left where it is": {"made-up reason": 1},
        "staying where it is": {}}


def test_moving_keeps_its_plan_outside_then_moves_and_proves_every_file(tmp_path):
    videos = [_file(tmp_path / "library/as it was" / name) for name in ("one.mp4", "two.mp4")]
    plan_file = tmp_path / "outside the library/plan.json"

    unproved = library_reorganization.moved_and_proved(
        plan_file, lambda: library_reorganization.planned(_move(video, tmp_path / "library/items" / video.name) for video in videos))

    assert unproved == []
    assert sorted(file.name for file in (tmp_path / "library").rglob("*.mp4")) == ["one.mp4", "two.mp4"]
    assert not any(video.exists() for video in videos)
    assert len(library_reorganization.kept(plan_file).moves) == 2


def test_nothing_moves_and_no_plan_is_kept_while_the_plan_leaves_any_file_where_it_is(tmp_path):
    video, odd = _file(tmp_path / "library/as it was/one.mp4"), _file(tmp_path / "library/as it was/odd.txt")
    plan_file = tmp_path / "outside the library/plan.json"

    with pytest.raises(library_reorganization.SomethingIsLeft, match="made-up reason"):
        library_reorganization.moved_and_proved(plan_file, lambda: library_reorganization.planned(
            [_move(video, tmp_path / "library/items/one.mp4")], [Left(odd, "made-up reason")]))

    assert (video.exists(), plan_file.exists()) == (True, False)


def test_carried_out_in_batches_it_stops_for_the_wait_after_each_batch_it_moved_and_after_the_last(tmp_path):
    videos = [_file(tmp_path / f"as it was/video {number}.mp4") for number in range(6)]
    plan = library_reorganization.planned(_move(video, tmp_path / "items" / video.name) for video in videos)
    library_reorganization.carry_out(library_reorganization.planned(plan.moves[:1]))
    home_at_each_wait = []

    library_reorganization.carry_out(plan, batches=library_reorganization.Batches(
        of=2, then=lambda _plan: home_at_each_wait.append(len(list((tmp_path / "items").iterdir())))))

    assert home_at_each_wait == [3, 5, 6]


def test_a_second_run_carries_out_the_plan_the_first_kept_and_never_plans_a_half_moved_library(tmp_path):
    videos = [_file(tmp_path / "library/as it was" / name) for name in ("one.mp4", "two.mp4")]
    plan_file = tmp_path / "outside the library/plan.json"
    plan = library_reorganization.planned(_move(video, tmp_path / "library/items" / video.name) for video in videos)
    library_reorganization.keep(plan, plan_file)
    library_reorganization.carry_out(library_reorganization.planned(plan.moves[:1]))

    def planning_again():
        raise AssertionError("planned a library that was already half moved")

    assert library_reorganization.moved_and_proved(plan_file, planning_again) == []
    assert sorted(file.name for file in (tmp_path / "library/items").iterdir()) == ["one.mp4", "two.mp4"]


def test_every_folder_of_the_layout_is_made_for_each_subcategory_the_plan_files_into_even_when_empty(tmp_path):
    video = _file(tmp_path / "as it was/one.mp4")
    filed = "videos/2D/landscape/non_AI/full/a source"
    plan = library_reorganization.planned([_move(video, tmp_path / "items/originals" / filed / "one.mp4")])

    library_reorganization.make_every_folder(plan, tmp_path, projections=("a projection",), flicks="a made-up word")

    assert (tmp_path / "items/enhanced/videos/2D/portrait/non_AI/full/a source").is_dir()
    assert (tmp_path / "metadata/trash/videos/VR/a projection/non_AI/full/a source").is_dir()
    assert (tmp_path / "funscripts/non_trash" / filed).is_dir()
    assert not (tmp_path / "items/enhanced/videos/VR").exists()
    assert {len(folder.relative_to(tmp_path).parts) for folder in tmp_path.rglob("*")
            if folder.is_dir() and not any(folder.iterdir()) and folder.name != "as it was"} == {8}


def test_a_file_that_is_neither_where_it_was_nor_in_its_home_is_found(tmp_path):
    here, moved, gone = (_file(tmp_path / "as it was" / name) for name in ("here.mp4", "moved.mp4", "gone.mp4"))
    plan = library_reorganization.planned(_move(video, tmp_path / "items" / video.name) for video in (here, moved, gone))
    library_reorganization.carry_out(library_reorganization.planned(plan.moves[1:2]))
    gone.unlink()

    assert [move.source for move in library_reorganization.in_neither_place(plan)] == [gone]


_A_PLACE = "videos/2D/portrait/AI/origenerator/a_workflow"


def _two_funscripts_wanting_one_home(tmp_path, holds: tuple[bytes, bytes]):
    kept, spare = (_file(tmp_path / "library" / folder / "one.funscript", held) for folder, held in zip("ab", holds, strict=True))
    home = tmp_path / "library/funscripts/non_trash" / _A_PLACE / "one.funscript"
    return kept, spare, home, library_reorganization.planned(
        [Move(kept, home, "funscripts", len(holds[0])), Move(spare, home, "funscripts", len(holds[1]))])


def test_of_files_wanting_one_home_and_holding_the_same_one_goes_home_and_the_spare_is_deleted(tmp_path):
    _kept, _spare, home, wanting = _two_funscripts_wanting_one_home(tmp_path, (b"same", b"same"))
    plan_file = tmp_path / "outside the library/plan.json"
    waits = []

    unproved = library_reorganization.moved_and_proved(
        plan_file, lambda: library_reorganization.with_one_file_in_each_home(wanting),
        batches=library_reorganization.Batches(of=1, then=waits.append), way_out=tmp_path / "outside the library/out")

    assert library_reorganization.kept(plan_file).counts() == {
        "to move": {"funscripts": 1}, "cuts tied to the video they were cut from": {},
        "spare copies to delete": {"funscripts": 1},
        "marks to write into records": {}, "left where it is": {}, "staying where it is": {}}
    assert (unproved, len(waits)) == ([], 2)
    assert list(tmp_path.rglob("*.funscript")) == [home]


def test_of_files_wanting_one_home_that_differ_the_first_goes_home_and_the_other_to_the_trash_of_the_same_place(
        tmp_path):
    first, other, home, wanting = _two_funscripts_wanting_one_home(tmp_path, (b"one", b"another"))

    plan = library_reorganization.with_one_file_in_each_home(wanting)

    assert plan == library_reorganization.Plan(left=(), moves=(Move(first, home, "funscripts", 3), Move(
        other, tmp_path / "library/funscripts/trash" / _A_PLACE / "one.funscript", "funscripts", 7)))


def test_each_differing_file_wanting_one_home_gets_a_name_of_its_own_in_the_trash_and_a_copy_of_one_is_its_spare(
        tmp_path):
    library = tmp_path / "library"
    held = (b"first", b"second", b"third", b"second", b"fourth")
    files = [_file(library / "as it was" / str(number) / "one.mp4", holds) for number, holds in enumerate(held)]
    alone = _file(library / "as it was/trashed/one.mp4")
    home = library / "items/originals" / _A_PLACE / "one.mp4"
    trash = library / "items/trash" / _A_PLACE
    kind = "originals AI videos"

    plan = library_reorganization.with_one_file_in_each_home(library_reorganization.planned(
        [Move(alone, trash / "one.mp4", "trash AI videos", 7), *(Move(file, home, kind, 5) for file in files)]))

    assert {(move.source, move.home, move.kind) for move in plan.moves} == {
        (alone, trash / "one.mp4", "trash AI videos"), (files[0], home, kind),
        (files[1], trash / "one (2).mp4", "trash AI videos"), (files[2], trash / "one (3).mp4", "trash AI videos"),
        (files[4], trash / "one (4).mp4", "trash AI videos")}
    assert plan.spares == (library_reorganization.Spare(files[3], trash / "one (2).mp4", kind),)
    assert (plan.left, plan.wanting_one_home) == ((), ())


def test_a_file_wanting_a_home_another_already_has_is_set_apart_and_one_wanting_a_home_outside_the_layout_is_numbered(
        tmp_path):
    library = tmp_path / "library"
    has_it, wants_it = _file(library / "a/one.funscript", b"has it"), _file(library / "b/one.funscript", b"wants it")
    lists = [_file(library / folder / "list.txt", folder.encode()) for folder in "cd"]
    home = library / "funscripts/non_trash" / _A_PLACE / "one.funscript"
    settled = library_reorganization.planned([Move(has_it, home, "funscripts", 6)])

    plan = library_reorganization.with_one_file_in_each_home(replace(
        settled, wanting_one_home=(Move(wants_it, home, "funscripts", 8), *(
            Move(file, library / "app_data/a tool/list.txt", "kept in app_data", 1) for file in lists))))

    assert {(move.source, move.home) for move in plan.moves} == {
        (has_it, home), (wants_it, library / "funscripts/trash" / _A_PLACE / "one.funscript"),
        (lists[0], library / "app_data/a tool/list.txt"), (lists[1], library / "app_data/a tool/list (2).txt")}


def test_a_spare_copy_that_no_longer_holds_the_same_when_its_turn_comes_stops_the_move_and_is_kept(tmp_path):
    _kept, spare, _home, wanting = _two_funscripts_wanting_one_home(tmp_path, (b"same", b"same"))
    plan = library_reorganization.with_one_file_in_each_home(wanting)
    spare.write_bytes(b"changed since")

    with pytest.raises(library_reorganization.ASpareCopyDiffers):
        library_reorganization.carry_out(plan, way_out=tmp_path / "outside the library/out")

    assert spare.read_bytes() == b"changed since"
    assert [left.why for left in library_reorganization.unproved(plan)] == [
        library_reorganization.A_SPARE_COPY_IS_STILL_THERE]


def _a_mark_and_its_record(tmp_path):
    mark = _file(tmp_path / "library/marks/one.generated", b"")
    record = _file(tmp_path / "library/metadata/one.json", b'{"favorite": true}')
    return mark, record, library_reorganization.Plan(
        moves=(), left=(), marks=(library_reorganization.Mark(mark, record, "funscript_generated"),))


def test_a_mark_file_becomes_a_field_of_its_record_and_the_mark_leaves_the_library_and_is_deleted(tmp_path):
    mark, record, plan = _a_mark_and_its_record(tmp_path)

    unproved = library_reorganization.moved_and_proved(tmp_path / "state/plan.json", lambda: plan,
                                                       way_out=tmp_path / "way out")

    assert (unproved, plan.counts()["marks to write into records"]) == ([], {"funscript_generated": 1})
    assert json.loads(record.read_text(encoding="utf-8")) == {"favorite": True, "funscript_generated": True}
    assert (mark.exists(), list((tmp_path / "way out").iterdir())) == (False, [])


def test_a_moved_file_is_proved_by_where_it_is_and_its_size_without_being_opened(tmp_path, monkeypatch):
    video = _file(tmp_path / "a pcloud drive/as it was/video one.mp4")
    plan = library_reorganization.planned([_move(video, tmp_path / "a pcloud drive/items/originals/video one.mp4")])
    library_reorganization.carry_out(plan)

    def opened(*_asked, **_how):
        raise AssertionError("the proof opened a file")

    with monkeypatch.context() as nothing_opens:
        nothing_opens.setattr("builtins.open", opened)
        nothing_opens.setattr("os.open", opened)
        unproved = library_reorganization.unproved(plan)

    assert unproved == []


def test_a_mark_still_there_or_a_record_that_does_not_say_what_the_mark_said_is_not_proved(tmp_path):
    mark, record, plan = _a_mark_and_its_record(tmp_path)

    before = library_reorganization.unproved(plan)
    library_reorganization.carry_out(plan, way_out=tmp_path / "way out")
    record.write_text("{}", encoding="utf-8")

    assert (before, library_reorganization.unproved(plan)) == (
        [Left(mark, library_reorganization.A_MARK_IS_STILL_THERE)],
        [Left(record, library_reorganization.ITS_RECORD_DOES_NOT_SAY_SO)])


def _four_videos_and_their_plan(tmp_path):
    videos = [_file(tmp_path / f"library/as it was/video {number}.mp4") for number in (1, 2, 3, 4)]
    return videos, library_reorganization.planned(
        _move(video, tmp_path / "library/items" / video.name) for video in videos)


def test_staging_puts_each_file_in_its_home_as_well_and_leaves_it_where_it_was(tmp_path):
    videos, plan = _four_videos_and_their_plan(tmp_path)

    library_reorganization.stage(plan, tmp_path / "state/staged.json")

    assert all(video.samefile(tmp_path / "library/items" / video.name) for video in videos)


def test_staging_again_stages_what_is_new_and_passes_over_what_is_staged_or_gone_or_not_asked_for(tmp_path):
    (staged, gone, new, rewritten), plan = _four_videos_and_their_plan(tmp_path)
    library_reorganization.stage(library_reorganization.planned(plan.moves[:1]), tmp_path / "state/staged.json")
    gone.unlink()

    library_reorganization.stage(plan, tmp_path / "state/staged.json",
                                 can_be_staged=lambda move: move.source != rewritten)

    assert sorted(home.name for home in (tmp_path / "library/items").iterdir()) == [staged.name, new.name]


def test_staged_in_batches_it_stops_for_the_wait_after_each_batch_it_staged_and_after_the_last(tmp_path):
    _videos, plan = _four_videos_and_their_plan(tmp_path)
    library_reorganization.stage(library_reorganization.planned(plan.moves[:1]), tmp_path / "state/staged.json")
    staged_at_each_wait = []

    library_reorganization.stage(plan, tmp_path / "state/staged.json", batches=library_reorganization.Batches(
        of=2, then=lambda _plan: staged_at_each_wait.append(len(list((tmp_path / "library/items").iterdir())))))

    assert staged_at_each_wait == [3, 4]


def test_what_was_staged_is_written_down_outside_the_library_before_it_is_staged_and_kept_from_run_to_run(tmp_path):
    (first, second, _third, never), plan = _four_videos_and_their_plan(tmp_path)
    staged_file = tmp_path / "state/staged.json"
    written_down_at_the_first_wait = []
    library_reorganization.stage(library_reorganization.planned(plan.moves[:1]), staged_file)

    library_reorganization.stage(
        library_reorganization.planned(plan.moves[1:]), staged_file, can_be_staged=lambda move: move.source != never,
        batches=library_reorganization.Batches(of=1, then=lambda _plan: written_down_at_the_first_wait.append(
            len(library_reorganization.staged(staged_file)))))

    assert written_down_at_the_first_wait[0] == 3
    assert library_reorganization.staged(staged_file)[:2] == [
        (first, tmp_path / "library/items" / first.name), (second, tmp_path / "library/items" / second.name)]


def test_the_switch_passes_over_what_is_staged_moves_the_rest_and_proves_it_with_the_old_names_still_there(tmp_path):
    videos, plan = _four_videos_and_their_plan(tmp_path)
    library_reorganization.stage(library_reorganization.planned(plan.moves[:2]), tmp_path / "state/staged.json")

    unproved = library_reorganization.moved_and_proved(
        tmp_path / "state/plan.json", lambda: plan, part=library_reorganization.THE_SWITCH)

    assert (unproved, [video.exists() for video in videos]) == ([], [True, True, False, False])
    assert all((tmp_path / "library/items" / video.name).is_file() for video in videos)
    assert [wrong.why for wrong in library_reorganization.unproved(plan)] == [library_reorganization.NOT_IN_ITS_HOME] * 2


def test_the_cleanup_keeps_a_file_whose_home_is_the_place_it_was_already_in(tmp_path):
    stays = _file(tmp_path / "library/videos/stays where it is.png")
    plan = library_reorganization.planned([_move(stays, stays)])
    plan_file = tmp_path / "state/plan.json"
    library_reorganization.moved_and_proved(plan_file, lambda: plan, part=library_reorganization.THE_SWITCH)

    unproved = library_reorganization.moved_and_proved(
        plan_file, None, part=library_reorganization.THE_CLEANUP, way_out=tmp_path / "state/way out")

    assert (unproved, stays.read_bytes()) == ([], b"made up")


def test_the_cleanup_takes_the_old_name_of_each_staged_file_out_of_the_library_and_deletes_the_spare_copies(tmp_path):
    videos, plan = _four_videos_and_their_plan(tmp_path)
    spare = _file(tmp_path / "library/as it was/a copy of video 1.mp4")
    plan = replace(plan, spares=(library_reorganization.Spare(spare, plan.moves[0].home, "videos"),))
    plan_file, way_out = tmp_path / "state/plan.json", tmp_path / "state/way out"
    library_reorganization.stage(plan, tmp_path / "state/staged.json")
    switched = library_reorganization.moved_and_proved(plan_file, lambda: plan, part=library_reorganization.THE_SWITCH)
    there_after_the_switch = [file.exists() for file in (*videos, spare)]
    waits = []

    unproved = library_reorganization.moved_and_proved(
        plan_file, None, part=library_reorganization.THE_CLEANUP, way_out=way_out,
        batches=library_reorganization.Batches(of=2, then=waits.append))

    assert (switched, there_after_the_switch, unproved, len(waits)) == ([], [True] * 5, [], 3)
    assert sorted(file.name for file in (tmp_path / "library").rglob("*.mp4")) == [video.name for video in videos]
    assert (list((tmp_path / "library/as it was").iterdir()), list(way_out.iterdir())) == ([], [])


def test_a_staged_library_carried_out_whole_ends_with_each_file_in_its_home_alone(tmp_path):
    videos, plan = _four_videos_and_their_plan(tmp_path)
    library_reorganization.stage(library_reorganization.planned(plan.moves[:2]), tmp_path / "state/staged.json")

    library_reorganization.carry_out(plan, way_out=tmp_path / "state/way out")

    assert library_reorganization.unproved(plan) == []
    assert sorted(file.name for file in (tmp_path / "library").rglob("*.mp4")) == [video.name for video in videos]


def test_planned_anew_a_staged_home_that_is_no_longer_its_files_home_leaves_the_library_and_a_last_name_is_kept(
        tmp_path):
    (still, deleted, replaced, trashed), plan = _four_videos_and_their_plan(tmp_path)
    staged_file, plan_file = tmp_path / "state/staged.json", tmp_path / "state/plan.json"
    library_reorganization.stage(plan, staged_file)
    deleted.unlink()
    replaced.unlink()
    _file(replaced, b"made again")
    in_the_trash = trashed.rename(tmp_path / "library/as it was/trash of video 4.mp4")
    planned_now = library_reorganization.planned([
        plan.moves[0], _move(replaced, plan.moves[2].home),
        _move(in_the_trash, tmp_path / "library/items/trash" / trashed.name)])

    unproved = library_reorganization.moved_and_proved(
        plan_file, lambda: planned_now, part=library_reorganization.THE_SWITCH, way_out=tmp_path / "state/way out",
        staging=library_reorganization.Staging(staged_file, set_aside=tmp_path / "state/set aside"))

    assert (unproved, library_reorganization.staged(staged_file)) == ([], [(still, plan.moves[0].home)])
    assert {file.relative_to(tmp_path / "library/items").as_posix(): file.read_bytes()
            for file in (tmp_path / "library/items").rglob("*.mp4")} == {
        still.name: b"made up", replaced.name: b"made again", f"trash/{trashed.name}": b"made up"}
    assert (sorted(file.name for file in (tmp_path / "state/set aside").iterdir()),
            list((tmp_path / "state/way out").iterdir())) == ([deleted.name, replaced.name], [])
