"""Cleaning a Document's HTML before it's saved (Cycle 12).

The same allow-list as the website's own cleaner (web/js/utils/sanitize.js),
so what the website shows and what the server keeps match:

- formatting tags only (headings, bold and the like, lists, tables, links);
- no attributes, except safe links (http, https, mailto), @mention chips,
  text alignment on blocks, and checklists;
- scripts and styles go, contents and all; any other unknown tag goes but
  its text stays.

Pictures and videos wait for Files (Cycle 15), so they're dropped for now.
Uses Python's own HTML reader: nothing extra to install.
"""

import re
from html import escape, unescape
from html.parser import HTMLParser

ALLOWED = {
    "p", "br", "div", "span", "h2", "h3", "h4",
    "b", "strong", "i", "em", "u", "s", "strike", "mark", "code", "sub", "sup",
    "ul", "ol", "li", "blockquote", "pre", "hr", "a",
    "table", "thead", "tbody", "tr", "th", "td",
}  # fmt: skip
EMPTY = {"br", "hr"}  # no closing tag
DROP_WITH_CONTENTS = {"script", "style", "template", "iframe", "object", "noscript", "title"}

ALIGNABLE = {"p", "div", "h2", "h3", "h4", "li", "blockquote", "td", "th"}
ALIGN = re.compile(r"^\s*text-align:\s*(left|center|right|justify);?\s*$", re.I)
SAFE_LINK = re.compile(r"^(https?://|mailto:)", re.I)
USERNAME = re.compile(r"^[a-z0-9_.]{3,20}$")
# A mention chip keeps exactly these (and its data-username).
MENTION = {("class", "mention"), ("contenteditable", "false")}


def _keep(tag: str, name: str, value: str, mention: bool) -> bool:
    return (
        (tag == "a" and name == "href" and bool(SAFE_LINK.match(value)))
        or (mention and (name == "data-username" or (name, value) in MENTION))
        or (name == "style" and tag in ALIGNABLE and bool(ALIGN.match(value)))
        or (tag == "ul" and name == "class" and value == "checklist")
        or (tag == "li" and name == "data-checked" and value == "true")
    )


class _Cleaner(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.open: list[str] = []  # allowed tags still open, to close at the end
        self.skipping = 0  # inside <script> and the like

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in DROP_WITH_CONTENTS:
            self.skipping += 1
            return
        if self.skipping or tag not in ALLOWED:
            return
        values = {name: value or "" for name, value in attrs}
        mention = tag == "span" and bool(USERNAME.match(values.get("data-username", "")))
        kept = "".join(
            f' {name}="{escape(value, quote=True)}"'
            for name, value in values.items()
            if _keep(tag, name, value, mention)
        )
        self.out.append(f"<{tag}{kept}>")
        if tag not in EMPTY:
            self.open.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in DROP_WITH_CONTENTS:
            return
        self.handle_starttag(tag, attrs)
        if tag in ALLOWED and tag not in EMPTY and self.open and self.open[-1] == tag:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in DROP_WITH_CONTENTS:
            self.skipping = max(0, self.skipping - 1)
            return
        if self.skipping or tag not in ALLOWED or tag in EMPTY or tag not in self.open:
            return
        # Close anything left open inside it first, so the tags always nest.
        while self.open:
            last = self.open.pop()
            self.out.append(f"</{last}>")
            if last == tag:
                break

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            self.out.append(escape(data, quote=False))

    def cleaned(self) -> str:
        self.close()
        return "".join(self.out) + "".join(f"</{tag}>" for tag in reversed(self.open))


def clean_html(html: str) -> str:
    """Only the tags and attributes a Document may have."""
    cleaner = _Cleaner()
    cleaner.feed(html)
    return cleaner.cleaned()


def plain_text(html: str, limit: int = 300) -> str:
    """A Document's first words, for summaries (blocks become new lines)."""
    text = re.sub(r"<(br|/p|/div|/h[234]|/li|/blockquote|/tr)\b[^>]*>", "\n", html, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    lines = [" ".join(line.split()) for line in unescape(text).splitlines()]
    return "\n".join(line for line in lines if line)[:limit]
