from __future__ import annotations

from dataclasses import dataclass, field

from util import relative_dates
from util.html_query import Node, every_node, find_all_by_tag, parse_document, text_content

_SETTINGS = {
    "model", "action", "resolution", "aspect ratio", "quality",
    "seed", "created", "style", "creativity",
}
_THE_SIGN_IN = "Log In"


@dataclass(frozen=True)
class AsShown:
    prompt: str = ""
    negative_prompt: str = ""
    source_image_url: str = ""
    settings: dict[str, str] = field(default_factory=dict)


def as_shown(html: str, base_url: str) -> AsShown:
    document = parse_document(html)
    return AsShown(
        prompt=_under_the_heading(document, "p", "Prompt"),
        negative_prompt=_under_the_heading(document, "p", "Negative prompt"),
        source_image_url=_the_image_referenced(document, base_url),
        settings=_settings(document),
    )


def shows_a_sign_in(html: str) -> bool:
    return any(chunk.strip() == _THE_SIGN_IN for node in every_node(parse_document(html))
               if node.tag not in ("script", "style") for chunk in node.text_chunks)


def _next_element(node: Node) -> Node | None:
    if node.parent is None:
        return None
    siblings = node.parent.children
    return next(iter(siblings[siblings.index(node) + 1:]), None)


def _headed(document: Node, tag: str, heading: str) -> Node | None:
    for candidate in find_all_by_tag(document, tag):
        if text_content(candidate).strip() == heading:
            return _next_element(candidate)
    return None


def _under_the_heading(document: Node, tag: str, heading: str) -> str:
    content = _headed(document, tag, heading)
    return "" if content is None else text_content(content).strip()


def _the_image_referenced(document: Node, base_url: str) -> str:
    link = _headed(document, "h3", "Image reference")
    href = "" if link is None or link.tag != "a" else link.attrs.get("href", "")
    return f"{base_url}{href}" if href.startswith("/") else ""


def _settings(document: Node) -> dict[str, str]:
    found: dict[str, str] = {}
    for label in find_all_by_tag(document, "dt"):
        name = text_content(label).strip().rstrip(":").lower()
        value = _next_element(label)
        if name not in _SETTINGS or value is None or value.tag != "dd":
            continue
        key = name.replace(" ", "_")
        shown = text_content(value).strip()
        found[key] = relative_dates.as_iso_date(shown) if key == "created" else shown
    return found
