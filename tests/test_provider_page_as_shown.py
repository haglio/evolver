from __future__ import annotations

from tasks.provider_page_as_shown import as_shown, shows_a_sign_in

_BASE = "https://example.test"


def _setting(label: str, value: str) -> str:
    return (f'<div class="flex"><dt>{label}</dt>'
            f'<dd class="text-[15px]">{value}</dd></div>')


def _page(*parts: str) -> str:
    return "<html><body><main>" + "".join(parts) + "</main></body></html>"


_A_VIDEOS_PROMPT = ('<div class="flex flex-col"><p class="uppercase">Prompt</p>'
                    '<h1>a lantern drifting over a pond</h1>'
                    '<button>Show more</button><button aria-label="Copy prompt"></button></div>')
_ITS_DETAILS = ('<div><h3 class="uppercase">Details</h3><dl class="grid">'
                + _setting("Model:", "Example Model")
                + _setting("Action:", "Example Action")
                + _setting("Resolution:", "480x832")
                + _setting("Quality:", "High")
                + _setting("Seed:", "12345")
                + _setting("Created:", "3 Sept 2026")
                + "</dl></div>")


def test_a_page_as_shown_gives_its_prompt():
    assert as_shown(_page(_A_VIDEOS_PROMPT, _ITS_DETAILS), _BASE).prompt == \
        "a lantern drifting over a pond"


def test_a_page_as_shown_gives_its_labeled_settings_with_the_day_it_was_made():
    assert as_shown(_page(_A_VIDEOS_PROMPT, _ITS_DETAILS), _BASE).settings == {
        "model": "Example Model", "action": "Example Action", "resolution": "480x832",
        "quality": "High", "seed": "12345", "created": "2026-09-03"}


def test_a_setting_with_two_words_takes_an_underscore_and_an_unknown_one_is_left_out():
    page = _page(_A_VIDEOS_PROMPT, "<dl>" + _setting("Aspect Ratio:", "9:16")
                 + _setting("Upscaled:", "No") + "</dl>")

    assert as_shown(page, _BASE).settings == {"aspect_ratio": "9:16"}


def test_a_page_as_shown_gives_the_page_of_the_image_it_was_made_from():
    reference = ('<div><h3 class="uppercase">Image reference</h3>'
                 '<a href="/image/0000-image-one"><img src="x.webp"></a></div>')

    assert as_shown(_page(_A_VIDEOS_PROMPT, reference, _ITS_DETAILS), _BASE).source_image_url == \
        f"{_BASE}/image/0000-image-one"


def test_a_page_with_no_image_reference_names_none():
    assert as_shown(_page(_A_VIDEOS_PROMPT, _ITS_DETAILS), _BASE).source_image_url == ""


def test_an_image_page_as_shown_gives_its_negative_prompt():
    negative = ('<div class="flex flex-col"><p class="uppercase">Negative prompt</p>'
                '<p>blurry, dark</p></div>')

    assert as_shown(_page(_A_VIDEOS_PROMPT, negative), _BASE).negative_prompt == "blurry, dark"


def test_a_page_with_no_post_on_it_gives_nothing():
    found = as_shown(_page('<button>Log In</button>'), _BASE)

    assert (found.prompt, found.settings, found.source_image_url) == ("", {}, "")


def test_a_page_with_a_log_in_button_asks_for_a_sign_in():
    assert shows_a_sign_in(_page('<nav><button class="btn">Log In</button></nav>'))


def test_a_page_with_no_log_in_button_asks_for_none():
    assert not shows_a_sign_in(_page(_A_VIDEOS_PROMPT, '<button aria-label="Tokens">12</button>'))


def test_a_prompt_that_mentions_the_negative_prompt_is_not_taken_for_it():
    page = _page('<div><p>Prompt</p><h1>no Negative prompt here</h1></div>'
                 '<div><p>Negative prompt</p><p>blurry</p></div>')

    assert as_shown(page, _BASE).negative_prompt == "blurry"
