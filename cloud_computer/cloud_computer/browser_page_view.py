"""The page view: the page in front as the model reads it, written from browser-use's captured
tree (`SimplifiedNode`) in the shape of browser-use 1.0's accessibility list. One line per
numbered element, `[ref] role "name" = "value" states hints`; `## ` before a heading; the page's
visible words as lines between them; `*` before a reference new since the last look."""

import json
import re
from collections.abc import Iterable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace
from typing import Literal

from browser_use.browser.views import PageInfo
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
    NodeType,
    SimplifiedNode,
)

EMPTY = "Empty page (it may still be loading)."
# What a secret field holding anything shows as its value, Grok Bot's word for it.
REDACTED = "<redacted>"
# A secret field (a password or payment field, or one a private fill typed in) by its Chrome
# target and backend node: whether it holds anything, or that the page couldn't say.
type SecretField = Literal["filled", "empty", "unread"]
type Secrets = Mapping[tuple[str, int], SecretField]
_NAME_CHARS = 150
_VALUE_CHARS = 100
_OPTIONS_SHOWN = 4
# Roles that say nothing a tag doesn't say better.
_GENERIC = {"", "generic", "none", "presentation", "LabelText", "group", "RootWebArea"}
# An input type its role already says, or that only says "a text field".
_PLAIN_TYPES = {"", "text", "search", "checkbox", "radio", "submit", "button", "reset", "image"}
_DATE_FORMATS = {
    "date": "YYYY-MM-DD",
    "time": "HH:MM",
    "datetime-local": "YYYY-MM-DDTHH:MM",
    "month": "YYYY-MM",
    "week": "YYYY-W##",
}
# Attributes a field keeps as hints, under the name the view gives them.
_HINT_ATTRIBUTES = (
    ("pattern", "pattern"),
    ("min", "min"),
    ("max", "max"),
    ("step", "step"),
    ("minlength", "minlength"),
    ("maxlength", "maxlength"),
    ("accept", "accept"),
    ("data-mask", "mask"),
    ("data-inputmask", "mask"),
)
# Controls whose words are their name, even when they hold other controls.
_NAMED_BY_WORDS = {
    "button",
    "link",
    "tab",
    "menuitem",
    "menuitemcheckbox",
    "menuitemradio",
    "option",
    "checkbox",
    "radio",
    "switch",
    "treeitem",
}
_RANGES = {"slider", "progressbar", "meter", "scrollbar"}
_CELLS = {"cell", "gridcell", "columnheader", "rowheader"}
# Written between two table cells' words, so a row's columns stay apart.
_CELL_GAP = "|"
_SPACES = re.compile(r"\s+")
# Page words that would read as an element's number.
_LIKE_A_REFERENCE = re.compile(r"\[(\d+)\]")


def _norm(text: str | None) -> str:
    return _SPACES.sub(" ", text or "").strip()


def _fold(text: str) -> str:
    return _norm(text).lower()


def _clip(text: str, most: int) -> str:
    return f"{text[:most]}…" if len(text) > most else text


def _joined(words: list[str]) -> str:
    """`words` as one line, with no cell gap at either end."""
    while words and words[-1] == _CELL_GAP:
        words = words[:-1]
    while words and words[0] == _CELL_GAP:
        words = words[1:]
    return " ".join(words)


@dataclass(frozen=True)
class Control:
    """One numbered element's line. `refs` is the element and any numbered wrapper around it
    that holds nothing else, outermost first."""

    refs: tuple[int, ...]
    role: str
    name: str = ""
    value: str = ""
    states: tuple[str, ...] = ()
    hints: tuple[str, ...] = ()
    # A select's option count and first options, when its options have no lines of their own.
    options: str = ""
    # The role is the element's tag: the page gave it no role of its own.
    plain: bool = False
    # What tells an element with no name apart: its id (for FindPageElements' CSS) and the file
    # name of the image it shows.
    identity: str = ""
    image: str = ""

    def line(self, new: AbstractSet[int]) -> str:
        """The element's own number first, the numbers of the wrappers around it last."""
        *wrappers, own = (("*" if ref in new else "") + f"[{ref}]" for ref in self.refs)
        return " ".join(
            part
            for part in (
                own,
                self.role,
                f'"{self.name}"' if self.name else "",
                f"= {json.dumps(self.value, ensure_ascii=False)}" if self.value else "",
                *self.states,
                *self.hints,
                self.options,
                f"image={self.image}" if self.image and not self.name else "",
                f"#{self.identity}" if self.identity and not self.name else "",
                f"(in {' '.join(wrappers)})" if wrappers else "",
            )
            if part
        )

    def around(self, inner: "Control") -> "Control":
        """This wrapper and the one control it holds, as one line led by the control: the wrapper
        has no name of its own, or the same one. The wrapper's role stands in only for a
        control whose role is just its tag."""
        role = self if inner.plain else inner
        return Control(
            refs=self.refs + inner.refs,
            role=role.role,
            plain=role.plain,
            name=inner.name or self.name,
            value=inner.value or self.value,
            states=tuple(dict.fromkeys(inner.states + self.states)),
            hints=tuple(dict.fromkeys(inner.hints + self.hints)),
            identity=inner.identity or self.identity,
            options=inner.options or self.options,
            image=inner.image or self.image,
        )


@dataclass(frozen=True)
class Heading:
    text: str
    control: Control | None = None


type Line = Control | Heading | str


def render(
    root: SimplifiedNode | None,
    refs: Mapping[int, int],
    new: AbstractSet[int],
    secrets: Secrets,
) -> str:
    """The page view of the tree under `root`, numbering each element by `refs` (browser-use's
    selector index to Atlas's reference) and marking the references in `new`. It reads values
    only from the nodes' attributes and accessibility properties, which
    `browser_reading._without_values` cleared of what a private fill typed, and never the
    snapshot's live input values. A field in `secrets` shows `REDACTED` when it holds anything
    and no value when empty. When every element is new (a page just opened) none is marked: the
    mark would tell the model nothing."""
    if root is None:
        return EMPTY
    walk = _Walk(refs, secrets)
    walk.node(root)
    walk.flush()
    shown = {
        ref
        for line in walk.lines
        if isinstance(control := line.control if isinstance(line, Heading) else line, Control)
        for ref in control.refs
    }
    marked = frozenset[int]() if shown <= new else new
    return "\n".join(_written(line, marked) for line in walk.lines)


def page_scroll(info: PageInfo | None) -> str:
    """How much of the page is above and below the screen, in screens, as browser-use 0.13's
    agent is told it; nothing for a page that fits the screen."""
    if info is None or info.viewport_height <= 0:
        return ""
    above = f"{info.pixels_above / info.viewport_height:.1f}"
    below = f"{info.pixels_below / info.viewport_height:.1f}"
    if above == below == "0.0":
        return ""
    more = "; scroll down to see more" if float(below) > 0.2 else ""
    return f"Page: {above} pages above, {below} pages below{more}."


def _written(line: Line, new: AbstractSet[int]) -> str:
    if isinstance(line, Control):
        return line.line(new)
    if isinstance(line, Heading):
        return "## " + (line.control.line(new) if line.control else line.text)
    return line


@dataclass
class _Walk:
    refs: Mapping[int, int]
    secrets: Secrets
    lines: list[Line] = field(default_factory=list[Line])
    words: list[str] = field(default_factory=list[str])
    said: str = ""

    def flush(self) -> None:
        """Write the words gathered as one line, unless they only say again the name of the
        control just before them (a checkbox's label after it)."""
        text, self.words = _joined(self.words), []
        last = self.lines[-1] if self.lines else None
        if text and not (isinstance(last, Control) and _fold(text) == _fold(last.name)):
            self.lines.append(_LIKE_A_REFERENCE.sub(r"\\[\1]", text))

    def children(self, node: SimplifiedNode) -> None:
        for child in node.children:
            self.node(child)

    def apart(self, nodes: Iterable[SimplifiedNode], said: str) -> list[Line]:
        """The lines `nodes` write on their own, with `said` already said around them."""
        outer = (self.lines, self.words, self.said)
        self.lines, self.words, self.said = [], [], said
        for each in nodes:
            self.node(each)
        self.flush()
        written = self.lines
        self.lines, self.words, self.said = outer
        return written

    def node(self, node: SimplifiedNode) -> None:
        original = node.original_node
        if node.excluded_by_parent:
            self.children(node)
        elif original.node_type == NodeType.TEXT_NODE:
            self.text(node)
        elif original.node_type != NodeType.ELEMENT_NODE or not node.should_display:
            self.children(node)
        elif node.is_interactive and node.selector_index in self.refs:
            self.control(node)
        elif original.tag_name == "svg":
            return
        elif _heading(original):
            self.heading(node)
        elif original.tag_name in ("iframe", "frame"):
            self.frame(node)
        elif original.should_show_scroll_info:
            self.flush()
            scroll = _scrolled(original)
            self.lines.append(f"scrollable ({scroll})" if scroll else "scrollable")
            self.children(node)
            self.flush()
        elif _cell(original):
            if self.words and self.words[-1] != _CELL_GAP:
                self.words.append(_CELL_GAP)
            self.children(node)
        elif _inline(original):
            self.children(node)
        else:
            self.flush()
            self.children(node)
            self.flush()

    def text(self, node: SimplifiedNode) -> None:
        original = node.original_node
        words = _norm(original.node_value)
        if (
            not original.snapshot_node
            or not original.is_visible
            or node.ignored_by_paint_order
            or not words
            or (len(words) == 1 and not words.isalnum())
            or _fold(words) in self.said
        ):
            return
        self.words.append(words)

    def heading(self, node: SimplifiedNode) -> None:
        self.flush()
        inside = self.apart(node.children, self.said)
        texts = [line for line in inside if isinstance(line, str)]
        controls = [line for line in inside if isinstance(line, Control)]
        if len(controls) == 1 and all(_fold(text) in _fold(controls[0].name) for text in texts):
            self.lines.append(Heading("", controls[0]))
            return
        if texts:
            self.lines.append(Heading(" ".join(texts)))
        self.lines.extend(line for line in inside if not isinstance(line, str))

    def frame(self, node: SimplifiedNode) -> None:
        self.flush()
        original = node.original_node
        title = _norm((original.attributes or {}).get("title")) or _norm(
            original.ax_node.name if original.ax_node else ""
        )
        inside = self.apart(node.children, self.said)
        hidden = original.hidden_elements_info
        if hidden:
            shown = "; ".join(
                f'{each["tag"]} "{each["text"]}" ~{each["pages"]} pages down' for each in hidden[:3]
            )
            inside.append(f"(more in this frame below: {shown}{'; …' if len(hidden) > 3 else ''})")
        elif original.has_hidden_content:
            inside.append("(more in this frame below)")
        if not inside:
            return
        self.lines.append(
            "--- frame" + (f' "{_clip(title, _NAME_CHARS)}"' if title else "") + " ---"
        )
        self.lines.extend(inside)
        self.lines.append("--- end of frame ---")

    def control(self, node: SimplifiedNode) -> None:
        self.flush()
        original = node.original_node
        index = node.selector_index
        assert index is not None
        own = _control(
            original,
            self.refs[index],
            self.secrets.get((str(original.target_id), original.backend_node_id)),
        )
        holds = _holds_controls(node)
        field = original.tag_name in ("input", "select", "textarea")
        if field:
            # A field is named by its label, never by what it holds; a list whose options are
            # numbered shows them as lines of their own.
            own = replace(own, options="") if holds else own
        elif holds and not _labelled(original):
            # A name made of all its words would say again what the controls it holds say: a
            # button is named by its own words alone, a container by none.
            words = _subtree_words(node, into_controls=False) if own.role in _NAMED_BY_WORDS else ""
            own = replace(own, name=_clip(words, _NAME_CHARS))
        elif _properties(original).get("editable") and not holds:
            # An editor's words are what it holds, not its name.
            own = replace(own, value=own.value or _clip(_subtree_words(node), _VALUE_CHARS))
        elif not own.name and not original.should_show_scroll_info and not holds:
            words = _subtree_words(node)
            label, image = _inner_label(original)
            own = replace(own, name=words if 0 < len(words) <= _NAME_CHARS else label, image=image)
        if (
            self.lines
            and isinstance(last := self.lines[-1], str)
            and _fold(last) == _fold(own.name)
        ):
            self.lines.pop()
        if (field and not holds) or original.tag_name == "svg":
            self.lines.append(own)
            return
        said = _fold(f"{self.said} {own.name} {own.value}")
        inside = self.apart(node.children, said)
        if field:
            self.lines.extend([own, *(line for line in inside if not isinstance(line, str))])
            return
        if original.tag_name in ("iframe", "frame") and inside:
            inside.append("--- end of frame ---")
        if (
            len(inside) == 1
            and isinstance(only := inside[0], Control)
            and not own.value
            and (not own.name or _fold(only.name) == _fold(own.name))
        ):
            self.lines.append(own.around(only))
            return
        self.lines.append(own)
        self.lines.extend(inside)


def _heading(node: EnhancedDOMTreeNode) -> bool:
    return (node.ax_node is not None and node.ax_node.role == "heading") or bool(
        re.fullmatch(r"h[1-6]", node.tag_name)
    )


def _cell(node: EnhancedDOMTreeNode) -> bool:
    styles = node.snapshot_node.computed_styles if node.snapshot_node else None
    role = node.ax_node.role if node.ax_node else None
    return role in _CELLS or (styles or {}).get("display") == "table-cell"


def _inline(node: EnhancedDOMTreeNode) -> bool:
    if node.tag_name == "br":
        return False
    styles = node.snapshot_node.computed_styles if node.snapshot_node else None
    display = (styles or {}).get("display", "inline")
    return display.startswith("inline") or display in ("contents", "table-cell", "none")


def _labelled(node: EnhancedDOMTreeNode) -> bool:
    attributes = node.attributes or {}
    return any(attributes.get(each) for each in ("aria-label", "aria-labelledby", "title", "alt"))


def _holds_controls(node: SimplifiedNode) -> bool:
    return any(child.is_interactive or _holds_controls(child) for child in node.children)


def _subtree_words(node: SimplifiedNode, *, into_controls: bool = True) -> str:
    """The visible words under `node` (up to a name's length), with or without those of the
    controls it holds."""
    words: list[str] = []
    stack = list(reversed(node.children))
    while stack and len(" ".join(words)) <= _NAME_CHARS:
        each = stack.pop()
        original = each.original_node
        if original.node_type != NodeType.TEXT_NODE:
            if _cell(original) and words and words[-1] != _CELL_GAP:
                words.append(_CELL_GAP)
            if into_controls or not each.is_interactive:
                stack.extend(reversed(each.children))
        elif (
            original.snapshot_node
            and original.is_visible
            and not each.ignored_by_paint_order
            and (text := _norm(original.node_value))
        ):
            words.append(text)
    return _joined(words)


def _properties(node: EnhancedDOMTreeNode) -> dict[str, object]:
    ax = node.ax_node
    return {each.name: each.value for each in (ax.properties or [])} if ax else {}


def _control(node: EnhancedDOMTreeNode, ref: int, secret: SecretField | None) -> Control:
    attributes = node.attributes or {}
    properties = _properties(node)
    tag = node.tag_name
    kind = attributes.get("type", "").lower() if tag == "input" else ""
    role, plain = _role(node, kind, properties)
    name = _name(node, attributes)
    shown = {"filled": REDACTED, "empty": "", "unread": ""}
    value = shown[secret] if secret else _value(node, kind, properties)
    return Control(
        refs=(ref,),
        role=role,
        plain=plain,
        name=_clip(name, _NAME_CHARS),
        value="" if value == name else _clip(value, _VALUE_CHARS),
        states=_states(node, properties),
        hints=_hints(node, kind, role, attributes, properties)
        + (("value unread",) if secret == "unread" else ()),
        options=_listed(node),
        identity=_norm(attributes.get("id")),
    )


def _role(
    node: EnhancedDOMTreeNode, kind: str, properties: Mapping[str, object]
) -> tuple[str, bool]:
    """The role the line shows, and whether it is only the element's tag."""
    role = (node.ax_node.role if node.ax_node else None) or ""
    if node.tag_name == "select":
        return "select", False
    if kind == "file":
        return "file", False
    if role in _GENERIC:
        return ("textbox", False) if properties.get("editable") else (node.tag_name, True)
    # Chrome's own roles are capitalised (Date, Iframe); ARIA's are not.
    return role.lower(), False


def _name(node: EnhancedDOMTreeNode, attributes: Mapping[str, str]) -> str:
    """The accessible name, unless it is only an icon's symbol (✉) and the element has words."""
    names = [
        text
        for candidate in (
            node.ax_node.name if node.ax_node else None,
            attributes.get("aria-label"),
            attributes.get("title"),
            attributes.get("alt"),
        )
        if (text := _norm(candidate))
    ]
    return next(
        (each for each in names if any(c.isalnum() for c in each)), names[0] if names else ""
    )


def _value(node: EnhancedDOMTreeNode, kind: str, properties: Mapping[str, object]) -> str:
    # A password field's value is read only as whether it holds anything (`Secrets`).
    if kind == "password" or kind in ("checkbox", "radio"):
        return ""
    if node.tag_name == "select":
        return ", ".join(
            _norm(option.ax_node.name)
            for option in _options(node)
            if option.ax_node and _properties(option).get("selected") is True
        )
    if kind == "file":
        chosen = next(
            (
                str(each.get("valuenow"))
                for each in node._compound_children  # pyright: ignore[reportPrivateUsage] - browser-use keeps its compound controls under this name
                if each.get("valuenow") not in (None, "None")
            ),
            "",
        )
        return chosen
    for name in ("valuetext", "value"):
        if (value := properties.get(name)) not in (None, "") and not isinstance(value, bool):
            return _norm(str(value)) if node.tag_name != "textarea" else str(value).strip()
    if node.tag_name in ("input", "textarea"):
        return (node.attributes or {}).get("value", "").strip()
    return ""


def _options(node: EnhancedDOMTreeNode) -> list[EnhancedDOMTreeNode]:
    found: list[EnhancedDOMTreeNode] = []
    stack = list(reversed(node.children))
    while stack:
        each = stack.pop()
        if each.tag_name == "option":
            found.append(each)
        elif each.tag_name == "optgroup":
            stack.extend(reversed(each.children))
    return found


def _states(node: EnhancedDOMTreeNode, properties: Mapping[str, object]) -> tuple[str, ...]:
    states: list[str] = []
    checked = properties.get("checked")
    if checked is not None:
        states.append({"true": "checked", "mixed": "mixed"}.get(str(checked).lower(), "unchecked"))
    expanded = properties.get("expanded")
    if expanded is not None and node.tag_name != "select":
        states.append("expanded" if expanded else "collapsed")
    for name in ("selected", "disabled", "required", "readonly", "focused", "modal"):
        if properties.get(name) is True:
            states.append(name)
    if str(properties.get("pressed", "")).lower() == "true":
        states.append("pressed")
    if properties.get("invalid") not in (None, "false", False):
        states.append("invalid")
    return tuple(states)


def _hints(
    node: EnhancedDOMTreeNode,
    kind: str,
    role: str,
    attributes: Mapping[str, str],
    properties: Mapping[str, object],
) -> tuple[str, ...]:
    hints: list[str] = []
    name = _fold(_name(node, attributes))
    said_by_role = kind in (role, "file") or (kind == "number" and role == "spinbutton")
    if node.tag_name == "input" and kind not in _PLAIN_TYPES and not said_by_role:
        hints.append(f"type={kind}")
    if date := _DATE_FORMATS.get(kind) or _picker_format(attributes, kind):
        hints.append(f"format={date}")
    placeholder = _norm(attributes.get("placeholder") or attributes.get("aria-placeholder"))
    if placeholder and _fold(placeholder) != name:
        hints.append(
            f"placeholder={json.dumps(_clip(placeholder, _VALUE_CHARS), ensure_ascii=False)}"
        )
    for attribute, shown in _HINT_ATTRIBUTES:
        if (value := _norm(attributes.get(attribute))) and f"{shown}=" not in " ".join(hints):
            hints.append(f"{shown}={json.dumps(value) if ' ' in value else value}")
    # A native number field reports a range of 0 to 0 when it has none: only a slider's is told.
    for attribute in ("valuemin", "valuemax") if role in _RANGES else ():
        if (value := properties.get(attribute)) is not None and not any(
            hint.startswith(attribute[5:] + "=") for hint in hints
        ):
            hints.append(f"{attribute[5:]}={value}")
    if "multiple" in attributes:
        hints.append("multiple")
    if node.should_show_scroll_info and (scroll := _scrolled(node)):
        hints.append(f"scrollable ({scroll})")
    return tuple(hints)


def _listed(node: EnhancedDOMTreeNode) -> str:
    """A select's option count and first few options, as browser-use summarises them."""
    if node.tag_name != "select":
        return ""
    options = [_norm(each.ax_node.name if each.ax_node else "") for each in _options(node)]
    shown = " | ".join(_clip(each, 30) for each in options[:_OPTIONS_SHOWN])
    more = f" | … {len(options) - _OPTIONS_SHOWN} more" if len(options) > _OPTIONS_SHOWN else ""
    return f"options({len(options)}): {shown}{more}"


def _scrolled(node: EnhancedDOMTreeNode) -> str:
    """How far a scrolling element is scrolled, as browser-use measures it; nothing when it
    can't tell (a frame it says only "scroll" of)."""
    told = node.get_scroll_info_text()
    return "" if told == "scroll" else told


def _inner_label(node: EnhancedDOMTreeNode) -> tuple[str, str]:
    """For an element with no name or words: the first label an element inside it carries (an
    icon's title), and the file name of the first image inside it, as browser-use tells an
    image-only control apart."""
    label, image = "", ""
    stack, seen = list(reversed(node.children)), 0
    while stack and seen < 50 and not (label and image):
        each, seen = stack.pop(), seen + 1
        attributes = each.attributes or {}
        label = label or next(
            (
                text
                for key in ("aria-label", "title", "alt")
                if (text := _norm(attributes.get(key)))
            ),
            "",
        )
        source = attributes.get("src", "").strip() if each.tag_name == "img" else ""
        if source and not image and not source.lower().startswith("data:") and len(source) < 500:
            image = _clip(source.split("?")[0].split("#")[0].rstrip("/").rsplit("/")[-1], 60)
        stack.extend(reversed(each.children))
    return _clip(label, _NAME_CHARS), image


def _picker_format(attributes: Mapping[str, str], kind: str) -> str:
    """A script date picker's format, as browser-use reads it off a plain text field."""
    if kind not in ("", "text"):
        return ""
    if written := attributes.get("uib-datepicker-popup") or attributes.get("data-date-format"):
        return written
    classes = attributes.get("class", "").lower()
    if "data-datepicker" in attributes or "datepicker" in classes:
        return "mm/dd/yyyy"
    return ""
