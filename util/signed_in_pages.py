from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from app_support import site_chrome

from util.headless_browser import fetch_dom

NO_PROFILE = "no Chrome has been signed in to the site on this computer yet"
IN_USE = "the Chrome signed in to the site is in use"
SIGNED_OUT = "the Chrome kept for the site is signed out"


class WaitsForTheNextRun(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class SignedInPages:
    def __init__(self, browser: Path, *, profile: Path | None = None,
                 claim: site_chrome.Claim | None = None,
                 fetch: Callable[..., str] = fetch_dom):
        self._browser = browser
        self._profile = site_chrome.profile() if profile is None else profile
        self._claim = site_chrome.Claim() if claim is None else claim
        self._fetch = fetch

    def page(self, url: str) -> str:
        if not self._profile.is_dir():
            raise WaitsForTheNextRun(NO_PROFILE)
        try:
            self._claim.take()
        except site_chrome.InUse as held:
            raise WaitsForTheNextRun(IN_USE) from held
        try:
            return self._fetch(url, self._browser, profile_dir=self._profile)
        finally:
            self._claim.let_go()
