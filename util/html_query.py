from __future__ import annotations

from html.parser import HTMLParser


class Node:
    def __init__(self, tag: str, attrs: dict[str, str], parent: Node | None = None):
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.children: list[Node] = []
        self.text_chunks: list[str] = []


class _DocumentParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("document", {})
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs):
        node = Node(tag, {key: value or "" for key, value in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)
        self.stack.append(node)

    def handle_endtag(self, tag: str):
        if len(self.stack) > 1:
            self.stack.pop()

    def handle_startendtag(self, tag: str, attrs):
        node = Node(tag, {key: value or "" for key, value in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_data(self, data: str):
        self.stack[-1].text_chunks.append(data)


def parse_document(html: str) -> Node:
    parser = _DocumentParser()
    parser.feed(html)
    return parser.root


def text_content(node: Node) -> str:
    parts = list(node.text_chunks)
    parts.extend(text_content(child) for child in node.children)
    return "".join(parts)


def find_all_by_tag(node: Node, tag: str):
    if node.tag == tag:
        yield node
    for child in node.children:
        yield from find_all_by_tag(child, tag)


def every_node(node: Node):
    yield node
    for child in node.children:
        yield from every_node(child)
