from __future__ import annotations

from pathlib import Path

import pytest
from app_support import site_chrome

from util.signed_in_pages import IN_USE, NO_PROFILE, SignedInPages, WaitsForTheNextRun


def _fetched_into(read: list[tuple[str, Path]], html: str = "<html>shown</html>"):
    def fetch(url: str, browser: Path, *, profile_dir: Path) -> str:
        read.append((url, profile_dir))
        return html
    return fetch


def test_a_page_is_read_on_the_profile_signed_in_to_the_sites(tmp_path: Path):
    profile = tmp_path / "site_chrome"
    profile.mkdir()
    read: list[tuple[str, Path]] = []
    pages = SignedInPages(Path("chrome.exe"), profile=profile,
                          claim=site_chrome.Claim(tmp_path / "site_chrome.claim"),
                          fetch=_fetched_into(read))

    assert pages.page("https://example.test/image/one") == "<html>shown</html>"
    assert read == [("https://example.test/image/one", profile)]


def test_with_no_profile_signed_in_yet_no_chrome_is_started_and_the_page_waits(tmp_path: Path):
    read: list[tuple[str, Path]] = []
    pages = SignedInPages(Path("chrome.exe"), profile=tmp_path / "never made",
                          claim=site_chrome.Claim(tmp_path / "site_chrome.claim"),
                          fetch=_fetched_into(read))

    with pytest.raises(WaitsForTheNextRun) as waits:
        pages.page("https://example.test/image/one")

    assert (waits.value.reason, read, (tmp_path / "never made").exists()) == (NO_PROFILE, [], False)


def test_while_another_app_holds_the_profile_the_page_waits_for_the_next_run(tmp_path: Path):
    profile = tmp_path / "site_chrome"
    profile.mkdir()
    claim_file = tmp_path / "site_chrome.claim"
    read: list[tuple[str, Path]] = []
    pages = SignedInPages(Path("chrome.exe"), profile=profile, claim=site_chrome.Claim(claim_file),
                          fetch=_fetched_into(read))

    with site_chrome.Claim(claim_file).taken(), pytest.raises(WaitsForTheNextRun) as waits:
        pages.page("https://example.test/image/one")

    assert (waits.value.reason, read) == (IN_USE, [])


def test_the_claim_is_let_go_once_the_page_is_read(tmp_path: Path):
    profile = tmp_path / "site_chrome"
    profile.mkdir()
    claim_file = tmp_path / "site_chrome.claim"
    pages = SignedInPages(Path("chrome.exe"), profile=profile, claim=site_chrome.Claim(claim_file),
                          fetch=_fetched_into([]))

    pages.page("https://example.test/image/one")

    with site_chrome.Claim(claim_file).taken():
        pass


def test_the_claim_is_let_go_when_chrome_fails(tmp_path: Path):
    profile = tmp_path / "site_chrome"
    profile.mkdir()
    claim_file = tmp_path / "site_chrome.claim"

    def fails(url: str, browser: Path, *, profile_dir: Path) -> str:
        raise RuntimeError("Browser DOM dump failed")

    pages = SignedInPages(Path("chrome.exe"), profile=profile, claim=site_chrome.Claim(claim_file),
                          fetch=fails)

    with pytest.raises(RuntimeError):
        pages.page("https://example.test/image/one")
    with site_chrome.Claim(claim_file).taken():
        pass
