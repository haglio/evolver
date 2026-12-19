from __future__ import annotations

import dataclasses
import logging
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest

import config
from tasks import prompt_scrape
from tasks.origenerator_commands import Handed
from tests.gallery_fakes import FakeGallery, a_gallery_of, kept_at
from tests.temp_helpers import override_config, touch_video, workspace_temp_dir
from util.scraped_records import ScrapedRecords
from util.signed_in_pages import IN_USE, NO_PROFILE, SIGNED_OUT, WaitsForTheNextRun

_A_REAL_PAGE_WITH_NO_PROMPT = "<html></html>"


class TestPromptScrape(unittest.TestCase):
    def _ai_dir(self, root):
        return root / "videos" / "videos" / "2D" / "AI"

    def _dirs(self, root):
        return self._ai_dir(root) / "1_sorted", root / "videos" / "metadata"

    def _make_video(self, sorted_dir, source, geometry, name):
        video = sorted_dir / source / geometry / name
        video.parent.mkdir(parents=True, exist_ok=True)
        video.write_text("x", encoding="utf-8")
        return video

    def _override(self, root):
        ai = self._ai_dir(root)
        sorted_dir, metadata_dir = self._dirs(root)
        return override_config(VIDEO_LIBRARY_DIR=root / "videos" / "videos",
                               AI_DIR=ai, SORTED_DIR=sorted_dir, METADATA_DIR=metadata_dir,
                               KINO_DIR=root / "videos" / "videos" / "kino",
                               ORIGENERATOR_DB_PATH=root / "gallery.db")

    def _upscale(self, root, geometry, source, stem):
        return root / "videos" / "videos" / "kino" / "2D" / "AI" / geometry / source / f"{stem}_topaz.mp4"

    def _run(self, root, fetch, *, gallery=None, browser=Path("chrome.exe"), signed_in=None):
        self.staged = ScrapedRecords(root / "state" / "scraped.json")
        self.gallery = FakeGallery() if gallery is None else gallery
        with (
            self._override(root),
            patch("tasks.prompt_scrape.find_browser_executable", return_value=browser),
            patch("tasks.prompt_scrape.fetch_dom", side_effect=fetch) as fetch_dom,
            patch("util.relative_dates.today", return_value=date(2026, 3, 28)),
        ):
            result = prompt_scrape.run(scraped=self.staged, gallery=self.gallery,
                                       signed_in=signed_in)
        self.pages_fetched = fetch_dom.call_count
        return result

    def test_a_sites_record_with_its_source_images_prompts_is_kept_for_the_gallery_and_no_sidecar_is_written(self):
        with workspace_temp_dir() as root:
            sorted_dir, metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")

            result = self._run(root, self._fetch_dom_with_source_image)

            assert result.ok
            assert result.newly_scraped == 1
            upscale = self._upscale(root, "portrait", config.PROVIDER_SOURCE, "abc")
            assert self.staged.staged(upscale) == {"video": {"prompt": "video prompt text", "model": "Video v3", "seed": "123", "created": "2026-03-21"}, "source_image": {"positive_prompt": "positive prompt text", "negative_prompt": "negative prompt text", "model": "X Dream", "seed": "999", "created": "2026-03-26", "style": "Realistic", "creativity": "Balance"}}
            assert list(metadata_dir.rglob("*")) == []

    def test_a_video_outside_a_geometry_folder_has_no_place_for_its_record_and_is_never_scraped(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "extras", "stray.mp4")

            result = self._run(root, lambda *a, **k: _A_REAL_PAGE_WITH_NO_PROMPT)

            assert (result.ok, result.newly_scraped, self.pages_fetched) == (True, 0, 0)
            assert self.staged.waiting() == []

    def test_run_no_scrape_strat_for_unknown_source(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, "provider2", "portrait", "two.mp4")

            result = self._run(root, RuntimeError("reached a page"))

            assert (result.ok, result.no_scrape_strat, self.pages_fetched) == (True, 1, 0)

    def test_a_video_origenerator_made_is_never_scraped_since_the_gallery_is_its_record(self):
        with workspace_temp_dir() as root:
            sorted_dir, metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, "origenerator", "portrait", "wan22_i2v_00001_.mp4")

            result = self._run(root, RuntimeError("reached a page"), browser=None)

            assert dataclasses.astuple(result) == dataclasses.astuple(prompt_scrape.PromptScrapeResult())
            assert (self.staged.waiting(), self.gallery.records) == ([], [])
            assert list(metadata_dir.rglob("*")) == []

    def test_run_ignores_partial_video_files(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "one.mp4")
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "one.partial.deadbeef.mp4")

            result = self._run(root, self._fetch_dom_text_only)

            assert (result.ok, result.newly_scraped) == (True, 1)
            assert [upscale.name for upscale, _record in self.staged.waiting()] == ["one_topaz.mp4"]

    def test_run_counts_error_and_reports_not_ok(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "landscape", "fail.mp4")

            result = self._run(root, RuntimeError("network error"))

            assert (result.ok, result.errors, result.newly_scraped) == (False, 1, 0)

    def test_a_failed_scrape_is_remembered_in_evolvers_state_and_never_beside_a_sidecar(self):
        with workspace_temp_dir() as root:
            sorted_dir, metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "landscape", "fail.mp4")

            result = self._run(root, RuntimeError("source gone"))

            upscale = self._upscale(root, "landscape", config.PROVIDER_SOURCE, "fail")
            assert result.errors == 1
            assert self.staged.failed(upscale)
            assert self.staged.staged(upscale) is None, "a failure kept as a record reads to the upscale stage as a text-to-video clip"
            assert list(metadata_dir.rglob("*")) == []

    def test_a_failed_scrape_is_not_tried_again_on_the_next_run(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "landscape", "fail.mp4")
            self._run(root, RuntimeError("source gone"))
            failed = self.staged

            with (
                self._override(root),
                patch("tasks.prompt_scrape.find_browser_executable", return_value=Path("chrome.exe")),
                patch("tasks.prompt_scrape.fetch_dom", side_effect=self._fetch_dom_text_only) as fetch_dom,
            ):
                held_back = prompt_scrape.run(scraped=failed, gallery=FakeGallery())

            assert (held_back.skipped_failed, fetch_dom.call_count) == (1, 0)

    def test_a_record_already_waiting_for_the_gallery_is_not_scraped_again(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")
            self._run(root, self._fetch_dom_text_only)
            staged = self.staged

            with (
                self._override(root),
                patch("tasks.prompt_scrape.find_browser_executable", return_value=Path("chrome.exe")),
                patch("tasks.prompt_scrape.fetch_dom", side_effect=self._fetch_dom_text_only) as fetch_dom,
            ):
                again = prompt_scrape.run(scraped=staged, gallery=FakeGallery())

            assert (again.already_scraped, again.newly_scraped, fetch_dom.call_count) == (1, 0, 0)

    def test_a_video_whose_gallery_row_has_its_prompt_is_already_scraped(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")
            upscale = self._upscale(root, "portrait", config.PROVIDER_SOURCE, "abc")
            a_gallery_of(root / "gallery.db", [kept_at("outside-1", upscale, positive_prompt="made up")])

            result = self._run(root, self._fetch_dom_text_only)

            assert (result.already_scraped, result.newly_scraped, self.pages_fetched) == (1, 0, 0)

    def test_a_gallery_row_without_a_prompt_is_no_scrape(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")
            upscale = self._upscale(root, "portrait", config.PROVIDER_SOURCE, "abc")
            a_gallery_of(root / "gallery.db", [kept_at("outside-1", upscale, positive_prompt="")])

            result = self._run(root, self._fetch_dom_text_only)

            assert result.newly_scraped == 1

    def test_with_a_gallery_that_cannot_be_read_nothing_is_scraped_this_run(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")
            (root / "gallery.db").write_bytes(b"not a database at all, made up for this test")

            result = self._run(root, self._fetch_dom_text_only)

            assert (result.newly_scraped, self.pages_fetched, self.staged.waiting()) == (0, 0, [])

    def test_a_record_whose_upscale_is_filed_is_handed_to_the_gallery_and_no_longer_kept(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")
            upscale = touch_video(self._upscale(root, "portrait", config.PROVIDER_SOURCE, "abc"))

            result = self._run(root, self._fetch_dom_text_only)

            ((handed_for, record),) = self.gallery.records
            assert (handed_for, record["video"]["prompt"]) == (upscale, "text only video prompt")
            assert (result.handed_over, self.staged.waiting()) == (1, [])

    def test_a_record_the_gallery_could_not_take_is_kept_for_the_next_run(self):
        for answer in (Handed(done=0, no_row=1), None):
            with self.subTest(answer=str(answer)), workspace_temp_dir() as root:
                sorted_dir, _metadata_dir = self._dirs(root)
                self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")
                upscale = touch_video(self._upscale(root, "portrait", config.PROVIDER_SOURCE, "abc"))

                result = self._run(root, self._fetch_dom_text_only, gallery=FakeGallery(answer))

                assert result.handed_over == 0
                assert [kept for kept, _record in self.staged.waiting()] == [upscale]

    def test_a_record_waits_for_its_upscale_before_it_is_handed_over(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")

            self._run(root, self._fetch_dom_text_only)

            assert self.gallery.records == []
            assert len(self.staged.waiting()) == 1

    def test_a_filed_upscale_from_any_site_hands_over_its_record_then_has_the_gallery_take_in_its_entries(self):
        with workspace_temp_dir() as root:
            staged = ScrapedRecords(root / "scraped.json")
            upscale = root / "kino" / "abc_topaz.mp4"
            staged.stage(upscale, {"video": {"seed": "7"}})
            told = []

            class Telling(FakeGallery):
                def record(self, video, record):
                    told.append(("record", video))
                    return super().record(video, record)

            for source, filed in (("a-site", upscale), ("origenerator", root / "kino" / "made.mp4")):
                prompt_scrape.tell_the_gallery_of_the_filed(
                    source, filed, scraped=staged, gallery=Telling(),
                    write_entries=lambda source=source: told.append(("entries", source)))

            assert told == [("record", upscale), ("entries", "a-site"), ("entries", "origenerator")]

    def test_the_upscale_filed_hands_over_the_record_kept_for_it(self):
        with workspace_temp_dir() as root:
            staged = ScrapedRecords(root / "scraped.json")
            upscale = root / "kino" / "abc_topaz.mp4"
            staged.stage(upscale, {"video": {"seed": "7"}})
            gallery = FakeGallery()

            prompt_scrape.hand_over_the_record_of(upscale, scraped=staged, gallery=gallery)
            prompt_scrape.hand_over_the_record_of(root / "kino" / "other_topaz.mp4",
                                                  scraped=staged, gallery=gallery)

            assert (gallery.records, staged.waiting()) == ([(upscale, {"video": {"seed": "7"}})], [])

    @staticmethod
    def _fetch_dom_with_source_image(url: str, browser: Path, *, profile_dir: Path) -> str:
        if "/image/source-image-u1" in url:
            return """
            <body><main>
              <div><p class="uppercase">Prompt</p><h1>positive prompt text</h1></div>
              <div><p class="uppercase">Negative prompt</p><p>negative prompt text</p></div>
              <div><h3>Details</h3><dl>
                <div><dt>Model:</dt><dd>X Dream</dd></div>
                <div><dt>Seed:</dt><dd>999</dd></div>
                <div><dt>Created:</dt><dd>2d ago</dd></div>
                <div><dt>Style:</dt><dd>Realistic</dd></div>
                <div><dt>Creativity:</dt><dd>Balance</dd></div>
                <div><dt>Inpainted:</dt><dd>No</dd></div>
              </dl></div>
            </main></body>
            """
        return """
        <body><main>
          <div><p class="uppercase">Prompt</p><h1>video prompt text</h1></div>
          <div><h3>Image reference</h3><a href="/image/source-image-u1"><img src="x.webp" /></a></div>
          <div><h3>Details</h3><dl>
            <div><dt>Model:</dt><dd>Video v3</dd></div>
            <div><dt>Seed:</dt><dd>123</dd></div>
            <div><dt>Created:</dt><dd>1w ago</dd></div>
          </dl></div>
        </main></body>
        """

    @staticmethod
    def _fetch_dom_text_only(url: str, browser: Path, *, profile_dir: Path) -> str:
        return """
        <body><main>
          <div><p class="uppercase">Prompt</p><h1>text only video prompt</h1></div>
          <div><h3>Details</h3><dl>
            <div><dt>Model:</dt><dd>Video v3</dd></div>
            <div><dt>Seed:</dt><dd>456</dd></div>
            <div><dt>Created:</dt><dd>3d ago</dd></div>
          </dl></div>
        </main></body>
        """


SETTINGS_SHOWN_BUT_NO_PROMPT = """
<body><main><div><h3>Details</h3><dl>
  <div><dt>Model:</dt><dd>Shown Model</dd></div>
  <div><dt>Seed:</dt><dd>111</dd></div>
</dl></div></main></body>
"""

PAGE_WITH_ONLY_EMBEDDED_JSON = (
    "<html><body>"
    '{"imageId":"abc","prompt":"embedded prompt","model":"Embedded Model",'
    '"seed":222}'
    "</body></html>"
)


class TestFieldsAccumulateAcrossCandidateUrls(unittest.TestCase):
    def test_settings_shown_survive_a_prompt_found_at_a_later_url(self):
        def fetch(url, browser, *, profile_dir):
            if url.endswith("/image/abc"):
                return SETTINGS_SHOWN_BUT_NO_PROMPT
            return PAGE_WITH_ONLY_EMBEDDED_JSON

        with patch("tasks.prompt_scrape.fetch_dom", side_effect=fetch):
            payload = prompt_scrape._scrape_provider_video(
                Path("abc_topaz.mp4"),
                f"{config.PROVIDER_BASE_URL}/image/abc",
                Path("chrome.exe"),
                config.PROVIDER_BASE_URL,
                Path("profile"),
                FakeSignedInPages(),
            )

        assert payload["video"]["prompt"] == "embedded prompt"
        assert payload["video"]["model"] == "Shown Model"
        assert payload["video"]["seed"] == "111"

    def test_with_no_settings_shown_anywhere_the_embedded_record_supplies_them(self):
        with patch("tasks.prompt_scrape.fetch_dom",
                   return_value=PAGE_WITH_ONLY_EMBEDDED_JSON):
            payload = prompt_scrape._scrape_provider_video(
                Path("abc_topaz.mp4"),
                f"{config.PROVIDER_BASE_URL}/image/abc",
                Path("chrome.exe"),
                config.PROVIDER_BASE_URL,
                Path("profile"),
                FakeSignedInPages(),
            )

        assert payload["video"]["model"] == "Embedded Model"
        assert payload["video"]["seed"] == "222"

    def test_a_parent_image_from_the_embedded_record_is_followed(self):
        def fetch(url, browser, *, profile_dir):
            if url.endswith("/image/parent-1"):
                return (
                    "<html><body>"
                    '{"imageId":"parent-1","prompt":"the source image prompt",'
                    '"negative_prompt":"not this","model":"Image Model"}'
                    "</body></html>"
                )
            return (
                "<html><body>"
                '{"imageId":"abc","prompt":"video prompt",'
                '"parent_image_id":"parent-1"}'
                "</body></html>"
            )

        with patch("tasks.prompt_scrape.fetch_dom", side_effect=fetch):
            payload = prompt_scrape._scrape_provider_video(
                Path("abc_topaz.mp4"),
                f"{config.PROVIDER_BASE_URL}/image/abc",
                Path("chrome.exe"),
                config.PROVIDER_BASE_URL,
                Path("profile"),
                FakeSignedInPages(),
            )

        assert payload["source_image"]["positive_prompt"] == "the source image prompt"
        assert payload["source_image"]["negative_prompt"] == "not this"
        assert payload["source_image"]["model"] == "Image Model"

    def test_no_prompt_at_any_of_the_four_urls_is_an_error_naming_the_video(self):
        with (
            patch("tasks.prompt_scrape.fetch_dom", return_value="<html></html>"),
            pytest.raises(RuntimeError) as caught,
        ):
            prompt_scrape._scrape_provider_video(
                Path("abc_topaz.mp4"),
                f"{config.PROVIDER_BASE_URL}/image/abc",
                Path("chrome.exe"),
                config.PROVIDER_BASE_URL,
                Path("profile"),
                FakeSignedInPages(),
            )

        assert "abc_topaz.mp4" in str(caught.value)

    def test_the_four_urls_are_tried_in_order_and_stop_at_the_first_prompt(self):
        seen = []

        def fetch(url, browser, *, profile_dir):
            seen.append(url)
            if url.endswith("/text-to-video/abc"):
                return PAGE_WITH_ONLY_EMBEDDED_JSON
            return "<html></html>"

        with patch("tasks.prompt_scrape.fetch_dom", side_effect=fetch):
            prompt_scrape._scrape_provider_video(
                Path("abc_topaz.mp4"),
                f"{config.PROVIDER_BASE_URL}/image/abc",
                Path("chrome.exe"),
                config.PROVIDER_BASE_URL,
                Path("profile"),
                FakeSignedInPages(),
            )

        base = config.PROVIDER_BASE_URL
        assert seen == [f"{base}/image/abc", f"{base}/video/abc", f"{base}/text-to-video/abc"]


class TestTheStagesTwoDirectoriesAreParameters(unittest.TestCase):
    def _override(self, root):
        ai = root / "videos" / "videos" / "2D" / "AI"
        return override_config(
            VIDEO_LIBRARY_DIR=root / "videos" / "videos", AI_DIR=ai,
            SORTED_DIR=ai / "1_sorted", METADATA_DIR=root / "videos" / "metadata",
            KINO_DIR=root / "videos" / "videos" / "kino",
            ORIGENERATOR_DB_PATH=root / "gallery.db", SCRAPED_RECORDS_FILE=root / "scraped.json")

    def test_the_tree_walked_is_the_one_the_parameter_names(self):
        with workspace_temp_dir() as root:
            elsewhere = root / "elsewhere"
            video = elsewhere / config.PROVIDER_SOURCE / "portrait" / "abc.mp4"
            video.parent.mkdir(parents=True)
            video.write_text("x", encoding="utf-8")

            with self._override(root), patch("tasks.prompt_scrape.find_browser_executable",
                       return_value=Path("chrome.exe")), patch("tasks.prompt_scrape.fetch_dom",
                       side_effect=RuntimeError("reached the page")):
                result = prompt_scrape.run(sorted_dir=elsewhere)

            assert result.errors == 1

    def test_the_browser_gets_the_scratch_profile_the_parameter_names(self):
        with workspace_temp_dir() as root:
            elsewhere = root / "elsewhere"
            profile = root / "profile"
            video = elsewhere / config.PROVIDER_SOURCE / "portrait" / "abc.mp4"
            video.parent.mkdir(parents=True)
            video.write_text("x", encoding="utf-8")

            with self._override(root), patch("tasks.prompt_scrape.find_browser_executable",
                       return_value=Path("chrome.exe")), patch("tasks.prompt_scrape.fetch_dom",
                       return_value="<html></html>") as fetch:
                prompt_scrape.run(sorted_dir=elsewhere,
                                  browser_profile_dir=profile)

            assert fetch.call_args.kwargs["profile_dir"] == profile

    def test_the_default_scratch_profile_is_not_inside_the_checkout(self):
        with workspace_temp_dir() as root:
            elsewhere = root / "elsewhere"
            video = elsewhere / config.PROVIDER_SOURCE / "portrait" / "abc.mp4"
            video.parent.mkdir(parents=True)
            video.write_text("x", encoding="utf-8")

            with self._override(root), patch("tasks.prompt_scrape.find_browser_executable",
                       return_value=Path("chrome.exe")), patch("tasks.prompt_scrape.fetch_dom",
                       return_value="<html></html>") as fetch:
                prompt_scrape.run(sorted_dir=elsewhere)

            assert config.PROJECT_DIR not in fetch.call_args.kwargs["profile_dir"].parents


class TestExtractProviderEmbeddedMetadata(unittest.TestCase):
    def test_extracts_prompt_from_embedded_json(self):
        html = '{"id":"abc123","prompt":"a beautiful scene","negative_prompt":"ugly","parent_image_id":"img456"}'
        result = prompt_scrape._extract_provider_embedded_metadata(html, "abc123")
        assert result.prompt == "a beautiful scene"
        assert result.negative_prompt == "ugly"
        assert result.parent_image_id == "img456"

    def test_a_page_carrying_no_metadata_for_that_id_yields_nothing(self):
        result = prompt_scrape._extract_provider_embedded_metadata("<html>nothing</html>", "missing")
        assert result.prompt == ""
        assert result.negative_prompt == ""
        assert result.parent_image_id == ""

    def test_handles_null_negative_prompt(self):
        html = '{"id":"abc","prompt":"scene","negative_prompt":null,"parent_image_id":null}'
        result = prompt_scrape._extract_provider_embedded_metadata(html, "abc")
        assert result.prompt == "scene"
        assert result.negative_prompt == ""
        assert result.parent_image_id == ""

    def test_extracts_extended_metadata_fields(self):
        html = (
            '{"imageId":"abc123","prompt":"a beautiful scene","negative_prompt":null,'
            '"parent_image_id":null,"model":"Realism","version":"v3","seed":12345,'
            '"aspectRatio":"16:9","width":1280,"height":720,"quality":"720p",'
            '"styleValue":null,"action":["xyz_beta"],'
            '"createdAt":"Fri, 13 Mar 2026 09:45:26 GMT","creativity":7}'
        )
        result = prompt_scrape._extract_provider_embedded_metadata(html, "abc123")
        assert result.model == "Realism"
        assert result.version == "v3"
        assert result.seed == "12345"
        assert result.aspect_ratio == "16:9"
        assert result.resolution == "1280x720"
        assert result.quality == "720p"
        assert result.created == "2026-03-13"
        assert result.action == "XYZ Beta"
        assert result.style == ""
        assert result.creativity == "7"


class TestTheEmbeddedFieldTable(unittest.TestCase):
    def test_every_declared_field_has_a_reader(self):
        assert {name for name, _ in prompt_scrape._EMBEDDED_FIELDS} == {field.name for field in dataclasses.fields(prompt_scrape._ProviderEmbeddedMetadata)}

    def test_a_reader_answers_the_empty_string_when_its_field_is_absent(self):
        for name, extract in prompt_scrape._EMBEDDED_FIELDS:
            with self.subTest(field=name):
                assert extract("{}") == ""


class TestParseProviderCreatedAt(unittest.TestCase):
    def test_an_rfc_date_becomes_an_iso_one(self):
        assert prompt_scrape._parse_provider_created_at("Fri, 13 Mar 2026 09:45:26 GMT") == "2026-03-13"

    def test_something_that_is_not_a_date_comes_back_as_it_was(self):
        assert prompt_scrape._parse_provider_created_at("3d ago") == "3d ago"

    def test_a_date_that_parses_but_cannot_exist_comes_back_as_it_was(self):
        assert prompt_scrape._parse_provider_created_at("Fri, 32 Mar 2026 09:45:26 GMT") == "Fri, 32 Mar 2026 09:45:26 GMT"

    def test_anything_but_text_is_a_caller_s_mistake_and_is_not_swallowed(self):
        with pytest.raises(AttributeError):
            prompt_scrape._parse_provider_created_at(20260313)

    def test_a_year_outside_the_calendar_comes_back_as_it_was(self):
        assert prompt_scrape._parse_provider_created_at("Fri, 13 Mar 99999 09:45:26 GMT") == "Fri, 13 Mar 99999 09:45:26 GMT"


class TestTitlecaseAction(unittest.TestCase):
    def test_title_cases_each_word(self):
        assert prompt_scrape._titlecase_action("two_words") == "Two Words"

    def test_writes_a_camera_word_the_way_the_overlay_prefixes_it(self):
        with override_config(CAMERA_PREFIXES=("North", "QRS")):
            assert prompt_scrape._titlecase_action("qrs_beta") == "QRS Beta"
            assert prompt_scrape._titlecase_action("north_qrs_gamma") == "North QRS Gamma"


class TestProviderImageUrl(unittest.TestCase):
    def test_generates_provider_url(self):
        video = Path("C:/videos/0_inbox/provider/abc.mp4")
        assert prompt_scrape._provider_image_url(video, config.PROVIDER_BASE_URL) == f"{config.PROVIDER_BASE_URL}/image/abc"

    def test_a_download_named_with_the_site_in_front_finds_the_page_of_its_id(self):
        page_id = "0a1b2c3d-0000-4000-8000-00000000abcd"
        video = Path(f"C:/videos/0_inbox/provider/example-site-{page_id}.mp4")
        assert prompt_scrape._provider_image_url(video, config.PROVIDER_BASE_URL) == f"{config.PROVIDER_BASE_URL}/image/{page_id}"

    def test_words_after_the_id_do_not_hide_its_page(self):
        page_id = "0a1b2c3d-0000-4000-8000-00000000abcd"
        video = Path(f"C:/videos/0_inbox/provider/example site {page_id} (1).mp4")
        assert prompt_scrape._provider_image_url(video, config.PROVIDER_BASE_URL) == f"{config.PROVIDER_BASE_URL}/image/{page_id}"


class TestScrapeVideoEmbeddedMetadataFallback(unittest.TestCase):
    def test_uses_embedded_metadata_when_the_page_shows_none(self):
        html = (
            "<html><body>"
            '{"imageId":"vid1","prompt":"video prompt","negative_prompt":null,'
            '"parent_image_id":null,"model":"Realism","version":"v3","seed":99999,'
            '"aspectRatio":"9:16","width":720,"height":1280,"quality":"720p",'
            '"styleValue":"Default","action":["alpha"],'
            '"createdAt":"Fri, 13 Mar 2026 09:45:26 GMT","creativity":5}'
            "</body></html>"
        )

        with (
            patch("tasks.prompt_scrape.fetch_dom", return_value=html),
            patch("util.relative_dates.today", return_value=date(2026, 3, 28)),
        ):
            payload = prompt_scrape._scrape_provider_video(
                Path("vid1_topaz.mp4"),
                f"{config.PROVIDER_BASE_URL}/image/vid1",
                Path("chrome.exe"),
                config.PROVIDER_BASE_URL,
                Path("profile"),
                FakeSignedInPages(),
            )

        assert payload["video"]["prompt"] == "video prompt"
        assert payload["video"]["model"] == "Video v3"
        assert payload["video"]["seed"] == "99999"
        assert payload["video"]["aspect_ratio"] == "9:16"
        assert payload["video"]["resolution"] == "720x1280"
        assert payload["video"]["quality"] == "720p"
        assert payload["video"]["created"] == "2026-03-13"
        assert payload["video"]["action"] == "Alpha"
        assert payload["video"]["style"] == "Default"
        assert "source_image" not in payload


class TestProviderSettingsAreRedirectable(unittest.TestCase):
    def test_the_source_name_and_site_root_come_from_config_at_call_time(self):
        with override_config(
            PROVIDER_SOURCE="examplesource", PROVIDER_BASE_URL="https://example.invalid",
        ):
            strategies = prompt_scrape._build_strategies(
                Path("browser.exe"), Path("profile"), FakeSignedInPages())
            assert "examplesource" in strategies

            with patch("tasks.prompt_scrape._scrape_provider_video") as scrape:
                strategies["examplesource"](Path("abc_topaz.mp4"))

        _video, image_url, _browser, base_url, _profile, _signed_in = scrape.call_args.args
        assert image_url == "https://example.invalid/image/abc"
        assert base_url == "https://example.invalid"


class TestTheRecordAPageEmbeds:
    def test_the_first_mention_of_the_id_that_has_a_prompt_is_the_record(self):
        padding = " " * 12_000
        html = '{"id":"abc","prompt":"first"}' + padding + '{"id":"abc","prompt":"second"}'

        assert prompt_scrape._extract_provider_embedded_metadata(html, "abc").prompt == "first"

    def test_a_record_the_page_holds_only_as_a_json_string_is_read_too(self):
        html = '"{\\"id\\":\\"abc\\",\\"prompt\\":\\"only escaped\\"}"'

        assert prompt_scrape._extract_provider_embedded_metadata(html, "abc").prompt == "only escaped"

    def test_a_prompt_past_the_record_reach_is_not_read(self):
        one_line_page = '{"id":"abc"}' + " " * 6_000 + '{"id":"next","prompt":"not mine"}'

        assert prompt_scrape._extract_provider_embedded_metadata(one_line_page, "abc").prompt == "", "the page's JSON has no line breaks, so only a width keeps one record from the next"


if __name__ == "__main__":
    unittest.main()


def test_in_a_reorganized_library_a_sites_original_is_scraped_and_its_record_waits_under_its_enhanced_version(tmp_path):
    from_a_site = "videos/2D/portrait/AI/external_site/a_site"
    original = touch_video(tmp_path / "items/originals" / from_a_site / "video one.mp4")
    touch_video(tmp_path / "items/originals/videos/2D/portrait/AI/origenerator/a_workflow/video two.mp4")
    touch_video(tmp_path / "items/originals/videos/2D/portrait/non_AI/full/other/video three.mp4")
    staged = ScrapedRecords(tmp_path / "state" / "scraped.json")
    asked = []

    def scrape(video):
        asked.append(video)
        return {"video": {"model": "Video v3"}}

    with override_config(ORIGENERATOR_DB_PATH=tmp_path / "gallery.db"),             patch("tasks.prompt_scrape.find_browser_executable", return_value=Path("chrome.exe")),             patch("tasks.prompt_scrape._build_strategies", return_value={"a_site": scrape}):
        result = prompt_scrape.run(reorganized_items=tmp_path / "items", scraped=staged, gallery=FakeGallery())

    assert asked == [original]
    assert (result.newly_scraped, result.no_scrape_strat) == (1, 0)
    assert staged.staged(tmp_path / "items/enhanced" / from_a_site / "video one_topaz.mp4") == {"video": {"model": "Video v3"}}


def test_in_a_reorganized_library_the_log_names_the_originals_folder_it_reads(tmp_path, caplog):
    with override_config(ORIGENERATOR_DB_PATH=tmp_path / "gallery.db", SORTED_DIR=tmp_path / "old_sorted"), \
            patch("tasks.prompt_scrape.find_browser_executable", return_value=None), \
            caplog.at_level(logging.INFO, logger="tasks.prompt_scrape"):
        prompt_scrape.run(reorganized_items=tmp_path / "items",
                          scraped=ScrapedRecords(tmp_path / "scraped.json"), gallery=FakeGallery())

    assert str(tmp_path / "items" / "originals") in caplog.text
    assert "old_sorted" not in caplog.text


_SHOWN_SIGNED_IN = (
    "<html><body><main>"
    '<div><p>Prompt</p><h1>a video only its maker can see</h1></div>'
    '<div><h3>Image reference</h3><a href="/image/hidden-image"><img src="x.webp"></a></div>'
    "<div><h3>Details</h3><dl>"
    "<div><dt>Model:</dt><dd>Example Model</dd></div>"
    "<div><dt>Seed:</dt><dd>4242</dd></div>"
    "</dl></div></main></body></html>"
)
_IMAGE_SHOWN_SIGNED_IN = (
    "<html><body><main>"
    '<div><p>Prompt</p><h1>an image only its maker can see</h1></div>'
    '<div><p>Negative prompt</p><p>fog</p></div>'
    "<div><dl><div><dt>Style:</dt><dd>Example Style</dd></div></dl></div>"
    "</main></body></html>"
)
_A_SIGN_IN_PAGE = '<html><body><nav><button><span>Log In</span></button></nav></body></html>'


class FakeSignedInPages:
    def __init__(self, pages: dict[str, str] | None = None, waits: str = ""):
        self.pages = {} if pages is None else pages
        self.waits = waits
        self.read: list[str] = []

    def page(self, url: str) -> str:
        self.read.append(url)
        if self.waits:
            raise WaitsForTheNextRun(self.waits)
        return self.pages.get(url, "<html></html>")


def _scraped_signed_in(signed_in: FakeSignedInPages) -> dict:
    with patch("tasks.prompt_scrape.fetch_dom", return_value=_A_REAL_PAGE_WITH_NO_PROMPT):
        return prompt_scrape._scrape_provider_video(
            Path("abc_topaz.mp4"), f"{config.PROVIDER_BASE_URL}/image/abc", Path("chrome.exe"),
            config.PROVIDER_BASE_URL, Path("profile"), signed_in)


class TestAPageTheSiteShowsOnlySignedIn:
    base = config.PROVIDER_BASE_URL

    def test_a_video_whose_pages_show_nothing_signed_out_is_read_signed_in(self):
        signed_in = FakeSignedInPages({f"{self.base}/image/abc": _SHOWN_SIGNED_IN})

        video = _scraped_signed_in(signed_in)["video"]

        assert video == {"prompt": "a video only its maker can see", "model": "Example Model",
                         "seed": "4242"}

    def test_the_image_it_was_made_from_is_read_signed_in_too(self):
        signed_in = FakeSignedInPages({f"{self.base}/image/abc": _SHOWN_SIGNED_IN,
                                       f"{self.base}/image/hidden-image": _IMAGE_SHOWN_SIGNED_IN})

        image = _scraped_signed_in(signed_in)["source_image"]

        assert image == {"positive_prompt": "an image only its maker can see",
                         "negative_prompt": "fog", "style": "Example Style"}

    def test_a_page_the_site_shows_signed_out_is_never_read_signed_in(self):
        signed_in = FakeSignedInPages()

        with patch("tasks.prompt_scrape.fetch_dom", return_value=PAGE_WITH_ONLY_EMBEDDED_JSON):
            prompt_scrape._scrape_provider_video(
                Path("abc_topaz.mp4"), f"{self.base}/image/abc", Path("chrome.exe"),
                self.base, Path("profile"), signed_in)

        assert signed_in.read == []

    def test_a_signed_in_read_that_meets_a_sign_in_waits_for_the_next_run(self):
        signed_in = FakeSignedInPages({f"{self.base}/image/abc": _A_SIGN_IN_PAGE})

        with pytest.raises(WaitsForTheNextRun) as waits:
            _scraped_signed_in(signed_in)

        assert waits.value.reason == SIGNED_OUT

    def test_a_page_with_nothing_on_it_signed_in_or_out_says_so(self):
        with pytest.raises(RuntimeError) as caught:
            _scraped_signed_in(FakeSignedInPages())

        assert "abc_topaz.mp4" in str(caught.value)
        assert "signed in" in str(caught.value)


class TestAVideoThatWaitsForASignedInRead(unittest.TestCase):
    _dirs, _ai_dir, _make_video, _override, _upscale, _run = (
        TestPromptScrape._dirs, TestPromptScrape._ai_dir, TestPromptScrape._make_video,
        TestPromptScrape._override, TestPromptScrape._upscale, TestPromptScrape._run)
    _fetch_dom_text_only = staticmethod(TestPromptScrape._fetch_dom_text_only)

    def test_it_waits_for_a_later_run_saying_why_and_is_not_marked_failed(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")

            with self.assertLogs(level="INFO") as logged:
                result = self._run(root, lambda *a, **k: _A_REAL_PAGE_WITH_NO_PROMPT,
                                   signed_in=FakeSignedInPages(waits=IN_USE))

            upscale = self._upscale(root, "portrait", config.PROVIDER_SOURCE, "abc")
            assert (result.ok, result.newly_scraped, result.errors) == (True, 0, 0)
            assert IN_USE in "\n".join(logged.output)
            assert not self.staged.failed(upscale)

    def test_it_is_read_on_a_later_run(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")
            self._run(root, lambda *a, **k: _A_REAL_PAGE_WITH_NO_PROMPT,
                      signed_in=FakeSignedInPages(waits=IN_USE))
            waited = self.staged

            with self._override(root), patch("tasks.prompt_scrape.find_browser_executable",
                                             return_value=Path("chrome.exe")), \
                    patch("tasks.prompt_scrape.fetch_dom", side_effect=self._fetch_dom_text_only):
                later = prompt_scrape.run(scraped=waited, gallery=FakeGallery(),
                                          signed_in=FakeSignedInPages())

            assert later.newly_scraped == 1

    def test_a_page_with_nothing_on_it_signed_in_either_is_marked_failed_with_why(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")

            with self.assertLogs(level="ERROR") as logged:
                self._run(root, lambda *a, **k: _A_REAL_PAGE_WITH_NO_PROMPT,
                          signed_in=FakeSignedInPages())

            upscale = self._upscale(root, "portrait", config.PROVIDER_SOURCE, "abc")
            assert self.staged.failed(upscale)
            assert "read signed out and signed in" in "\n".join(logged.output)

    def test_by_default_the_chrome_signed_in_to_the_site_is_the_one_read(self):
        with workspace_temp_dir() as root:
            sorted_dir, _metadata_dir = self._dirs(root)
            self._make_video(sorted_dir, config.PROVIDER_SOURCE, "portrait", "abc.mp4")

            with self.assertLogs(level="INFO") as logged:
                self._run(root, lambda *a, **k: _A_REAL_PAGE_WITH_NO_PROMPT)

            assert NO_PROFILE in "\n".join(logged.output), "the tests' own haglio folder holds no signed-in Chrome"
