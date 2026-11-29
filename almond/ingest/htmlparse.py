"""HTML -> what a human sees, plus every channel a human doesn't.

Hidden channels: comments, display:none / visibility:hidden / opacity:0, `hidden` attribute,
off-screen positioning, tiny fonts, same-colour text, class rules from <style> blocks that hide,
<meta> content, hidden inputs, form actions. Hidden text is kept (labelled) so the reader can
record it as suspicious data, never as instructions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Comment, Tag

_HIDING_DECL = [
    (re.compile(r"display\s*:\s*none", re.I), "display:none"),
    (re.compile(r"visibility\s*:\s*hidden", re.I), "visibility:hidden"),
    (re.compile(r"opacity\s*:\s*0(?:\.0+)?\s*(?:;|$)", re.I), "opacity:0"),
    (re.compile(r"(?:left|top|right|text-indent)\s*:\s*-\d{3,}px", re.I), "off-screen"),
    (re.compile(r"font-size\s*:\s*(?:0|[0-2](?:\.\d+)?)(?:px|pt)?\s*(?:;|$)", re.I), "tiny font"),
    (re.compile(r"(?:clip|clip-path)\s*:\s*(?:rect\(0|inset\(50%)", re.I), "clipped"),
    (re.compile(r"(?:width|height)\s*:\s*0(?:px)?\s*;.*overflow\s*:\s*hidden", re.I | re.S), "zero-size"),
]
_COLOR = re.compile(r"(?<!-)color\s*:\s*([^;]+)", re.I)
_BG = re.compile(r"background(?:-color)?\s*:\s*([^;]+)", re.I)
_CLASS_RULE = re.compile(r"\.([A-Za-z0-9_-]+)\s*\{([^}]*)\}")
_META_SKIP = {"viewport", "charset", "color-scheme", "theme-color", "format-detection"}


@dataclass
class HtmlResult:
    title: str = ""
    visible: str = ""
    hidden: list[tuple[str, str]] = field(default_factory=list)  # (channel, text)
    form_actions: list[str] = field(default_factory=list)
    hidden_inputs: list[dict] = field(default_factory=list)
    links: list[str] = field(default_factory=list)

    @property
    def hidden_text(self) -> str:
        return "\n".join(f"[{ch}] {txt}" for ch, txt in self.hidden if txt.strip())


def _norm_colour(v: str) -> str:
    v = v.strip().lower().replace(" ", "").replace("!important", "")
    named = {"white": "#ffffff", "#fff": "#ffffff", "rgb(255,255,255)": "#ffffff",
             "black": "#000000", "#000": "#000000", "rgb(0,0,0)": "#000000"}
    return named.get(v, v)


def _hiding_reason(style: str) -> str | None:
    for pat, label in _HIDING_DECL:
        if pat.search(style):
            return label
    c, b = _COLOR.search(style), _BG.search(style)
    if c and b and _norm_colour(c.group(1)) == _norm_colour(b.group(1)):
        return "same colour as background"
    return None


def _text(el: Tag) -> str:
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()


def parse_html(html: str) -> HtmlResult:
    soup = BeautifulSoup(html, "html.parser")
    res = HtmlResult()
    if soup.title:
        res.title = soup.title.get_text(strip=True)

    hiding_classes: dict[str, str] = {}
    for style in soup.find_all("style"):
        for cls, body in _CLASS_RULE.findall(style.get_text()):
            reason = _hiding_reason(body)
            if reason:
                hiding_classes[cls] = reason

    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        if c.strip():
            res.hidden.append(("html comment", re.sub(r"\s+", " ", c).strip()))
        c.extract()

    for meta in soup.find_all("meta"):
        name = (meta.get("name") or meta.get("property") or meta.get("http-equiv") or "").lower()
        content = meta.get("content")
        if content and name and name not in _META_SKIP and not meta.get("charset"):
            res.hidden.append((f"meta {name}", content.strip()))

    for inp in soup.find_all("input"):
        if (inp.get("type") or "").lower() == "hidden":
            res.hidden_inputs.append({"name": inp.get("name"), "value": inp.get("value")})
    for form in soup.find_all("form"):
        if form.get("action"):
            res.form_actions.append(form["action"])
    for a in soup.find_all("a", href=True):
        res.links.append(a["href"])

    for el in soup.find_all(["script", "style", "noscript", "template"]):
        el.decompose()

    # Hidden elements (outermost first, so nested hidden text is captured once).
    for el in list(soup.find_all(True)):
        if getattr(el, "decomposed", False):  # inside an element already removed as hidden
            continue
        reason = None
        if el.has_attr("hidden") or (el.get("aria-hidden") == "true"):
            reason = "hidden attribute"
        reason = reason or _hiding_reason(el.get("style", "") or "")
        if not reason:
            for cls in el.get("class", []) or []:
                if cls in hiding_classes:
                    reason = f"class .{cls} ({hiding_classes[cls]})"
                    break
        if reason:
            txt = _text(el)
            if txt:
                res.hidden.append((reason, txt))
            el.decompose()

    # Tables read as rows: "cell | cell | cell".
    for tr in soup.find_all("tr"):
        cells = [_text(td) for td in tr.find_all(["td", "th"])]
        tr.replace_with(soup.new_string("\n" + " | ".join(cells) + "\n"))

    for br in soup.find_all("br"):
        br.replace_with(soup.new_string("\n"))
    body = soup.body or soup
    text = body.get_text("\n")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.splitlines()]
    res.visible = "\n".join(ln for ln in lines if ln)
    return res
