"""Thin helpers on top of the `rpp` package's Element tree (loads/dumps/find),
used to read fields out of a template chunk and clone+mutate it per PT item.

We deliberately do NOT hand-author RPP's chunk/line syntax from scratch -- the
`rpp` package already parses/serializes it correctly (verified: it round-trips
quoting exactly the way Reaper itself does, only quoting values that contain
spaces). The source of truth for *which* fields a TRACK/ITEM/SOURCE/MARKER needs
is a real .rpp file saved by Reaper (see rpp_writer.py's `template_path`), not
guesswork.
"""

from __future__ import annotations

import copy

import rpp

Element = rpp.Element


def get_line(element: Element, key: str) -> list[str] | None:
    """First child matching key -- Element.find() already handles plain lines fine."""
    return element.find(key)


def set_line(element: Element, key: str, *values) -> None:
    """Replace the first line matching key, or append a new one if none exists."""
    str_values = [str(v) for v in values]
    line = get_line(element, key)
    if line is not None:
        line[1:] = str_values
    else:
        element.children.append([key, *str_values])


def clone(element: Element) -> Element:
    return copy.deepcopy(element)


def load_template(path) -> Element:
    with open(path, encoding="utf-8") as f:
        return rpp.loads(f.read())


def dump(root: Element) -> str:
    return rpp.dumps(root)
