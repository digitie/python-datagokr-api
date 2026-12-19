"""Shared response-envelope parsing and page-iteration helpers.

``services.openapi`` and ``services.standard`` each implement a ``list()``
method against a different data.go.kr response convention (different
envelope key casing, different total-count/error-code semantics, different
filter/param naming) -- that part is genuinely endpoint-specific and is
intentionally NOT unified here.

What *is* identical between the two modules is (a) decoding the raw JSON/XML
response body into a plain mapping plus a handful of small coercion helpers,
and (b) the page-by-page iteration loop that decides when to stop paging once
a ``list()`` method exists. Both are extracted here so the two service
modules stay in sync instead of drifting independently.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from typing import Any, Protocol, TypeVar
from xml.etree import ElementTree

from datagokr.exceptions import ResponseParseError, ValidationError


def _decode_text(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return content.decode("cp949")
        except UnicodeDecodeError:
            raise ResponseParseError("failed to decode response body as UTF-8 or CP949") from None


def parse_response(content: bytes) -> Mapping[str, Any]:
    """Decode a raw data.go.kr response body (JSON or XML) into a mapping."""
    without_bom = content[3:] if content.startswith(b"\xef\xbb\xbf") else content
    stripped = without_bom.lstrip()
    if not stripped:
        raise ResponseParseError("empty response body")
    if stripped.startswith((b"{", b"[")):
        text = _decode_text(content)
        try:
            loaded = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ResponseParseError(f"invalid JSON response: {exc.msg}") from None
        return loaded if isinstance(loaded, Mapping) else {"response": {"body": {"items": loaded}}}
    return xml_to_mapping(content)


def xml_to_mapping(content: bytes) -> Mapping[str, Any]:
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError:
        # Try decoding CP949/UTF-8 text in case an XML declaration/encoding failed raw bytes parsing
        text = _decode_text(content)
        try:
            root = ElementTree.fromstring(text)
        except ElementTree.ParseError as exc:
            raise ResponseParseError(f"invalid XML response: {exc}") from None
    if root.tag.lower() == "html":
        raise ResponseParseError("unexpected HTML response body")
    return {root.tag: element_to_value(root)}


def element_to_value(element: ElementTree.Element) -> Any:
    children = list(element)
    text = (element.text or "").strip()
    if not children:
        return text
    grouped: dict[str, Any] = {}
    for child in children:
        value = element_to_value(child)
        existing = grouped.get(child.tag)
        if existing is None:
            grouped[child.tag] = value
        elif isinstance(existing, list):
            existing.append(value)
        else:
            grouped[child.tag] = [existing, value]
    return grouped


def first(raw: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        value = raw.get(key)
        if value not in (None, ""):
            return value
    return None


def int_value(value: Any, default: int = 0) -> int:
    if value in (None, ""):
        return default
    try:
        return int(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return default


def optional_int_value(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


class _PageLike(Protocol):
    items: list[Any]
    num_of_rows: int

    @property
    def total_pages(self) -> int: ...


PageT = TypeVar("PageT", bound=_PageLike)


async def iter_pages(
    list_fn: Callable[..., Awaitable[PageT]],
    *,
    num_of_rows: Any,
    max_pages: int | None,
    filters: Mapping[str, Any],
) -> AsyncIterator[PageT]:
    """Page through ``list_fn`` until an end-of-results condition is hit.

    ``list_fn`` is expected to accept ``page_no``/``num_of_rows`` keyword
    arguments plus arbitrary filters -- this is exactly ``self.list`` on
    each of the two service classes.

    Stops when: a page comes back with no items, ``max_pages`` is reached,
    the declared total page count is reached (only trusted when the page
    has no ``total_count_known`` attribute, or has one that is truthy --
    see ``StandardOpenApiService.list``, which sets it to ``False`` when the
    upstream response omitted ``totalCount``), or a short page is returned
    *and* the declared total confirms that it is the last one.
    """
    if max_pages is not None and max_pages <= 0:
        raise ValidationError("max_pages must be greater than 0")
    page_no = 1
    seen = 0
    while True:
        page = await list_fn(page_no=page_no, num_of_rows=num_of_rows, **filters)
        yield page
        seen += len(page.items)
        if not page.items:
            return
        if max_pages is not None and page_no >= max_pages:
            return
        total_count_known = getattr(page, "total_count_known", True)
        if total_count_known and page.total_pages and page_no >= page.total_pages:
            return
        if len(page.items) < page.num_of_rows and _reached_known_end(
            page, seen=seen, total_count_known=total_count_known
        ):
            return
        page_no += 1


def _reached_known_end(page: Any, *, seen: int, total_count_known: bool) -> bool:
    """Whether a short page is genuinely the end of the stream.

    A page comes back short for two very different reasons: upstream ran out
    of rows, or a full upstream page lost rows to row-level validation. Only
    the declared total tells them apart, so a short page ends the stream only
    once the rows seen so far account for that total.

    With no trustworthy total we keep paging and let an empty page end it.
    That costs one extra request at the tail; treating the short page as the
    end instead would silently truncate the caller's data, and a caller has
    no way to notice a truncation that never raises.
    """
    if not total_count_known:
        return False
    total_count = getattr(page, "total_count", None)
    # ``OpenApiPage.total_count`` is ``int | None``; anything else means the
    # envelope did not carry a usable total.
    if not isinstance(total_count, int) or total_count <= 0:
        return False
    return seen >= total_count


async def iter_all(
    iter_pages_fn: Callable[..., AsyncIterator[PageT]],
    *,
    num_of_rows: Any,
    max_pages: int | None,
    filters: Mapping[str, Any],
) -> AsyncIterator[Any]:
    """Flatten ``iter_pages_fn``'s pages into a single item stream."""
    async for page in iter_pages_fn(num_of_rows=num_of_rows, max_pages=max_pages, **filters):
        for item in page.items:
            yield item
