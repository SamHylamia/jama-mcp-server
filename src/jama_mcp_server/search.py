"""Helpers for searching Jama items.

Jama searches items at `GET abstractitems`.
py_jama_rest_client's `get_abstract_items` fetches every page of a search, which can be thousands of items.
We therefore request the pages through the client's private Core, as attachments.py does, and stop at the limit.

The `contains` parameter matches whole words and ignores case.
"voltage" finds "Voltage", and "volt" finds nothing.
Several words in one value match as a phrase.
Several values match items that contain any of them.

The search also returns attachments, test plans, test cycles and test runs unless item types narrow it.
"""

import html
import logging
import re

from py_jama_rest_client.client import APIException

from .attachments import _require_core

logger = logging.getLogger(__name__)

_PAGE_SIZE = 50
_EXCERPT_LENGTH = 200
_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def resolve_item_types(jama_client, item_types: list[str]) -> list[int]:
    """
    Returns the item type IDs that `item_types` name.

    Each entry is an item type ID, a type key such as "REQ", or text from the type's name.
    Text matches every item type whose name contains it, so "requirement" selects all requirement types.
    Keys and names ignore case.
    """
    known = jama_client.get_item_types() or []
    ids: list[int] = []
    for wanted in item_types:
        wanted = str(wanted).strip()
        if wanted.isdigit():
            matches = [int(wanted)]
        else:
            matches = [t["id"] for t in known if str(t.get("typeKey", "")).lower() == wanted.lower()]
        if not matches:
            matches = [t["id"] for t in known if wanted.lower() in str(t.get("display", "")).lower()]
        if not matches:
            names = ", ".join(sorted(f'{t.get("display")} ({t.get("typeKey")})' for t in known))
            raise ValueError(f"No Jama item type matches '{wanted}'. The item types are: {names}.")
        ids.extend(i for i in matches if i not in ids)
    return ids


def search_items(
    jama_client,
    texts: list[str],
    project_id: str | None = None,
    item_type_ids: list[int] | None = None,
    modified_since: str | None = None,
    sort_by: str | None = None,
    limit: int = 20,
) -> dict:
    """
    Returns `total`, the number of items that match, and `items`, summaries of the first `limit` of them.

    `modified_since` is an ISO 8601 date or datetime.
    `sort_by` is a field name followed by `.asc` or `.desc`, e.g. `modifiedDate.desc`.
    """
    params: dict = {}
    if texts:
        params["contains"] = texts
    if project_id:
        params["project"] = project_id
    if item_type_ids:
        params["itemType"] = item_type_ids
    if modified_since:
        modified_since = modified_since.strip()
        params["modifiedDate"] = f"{modified_since}T00:00:00Z" if _DATE_ONLY.match(modified_since) else modified_since
    if sort_by:
        params["sortBy"] = sort_by

    items, total = _get_pages(jama_client, params, max(limit, 0))
    type_names = {t["id"]: t.get("display") for t in jama_client.get_item_types() or []}
    return {"total": total, "items": [_summarize(item, type_names, texts) for item in items]}


def _summarize(item: dict, type_names: dict, texts: list[str]) -> dict:
    fields = item.get("fields") or {}
    summary = {
        "id": item.get("id"),
        "document_key": item.get("documentKey"),
        "name": fields.get("name"),
        "item_type": type_names.get(item.get("itemType"), item.get("itemType")),
        "project_id": item.get("project"),
        "modified_date": item.get("modifiedDate"),
    }
    excerpt = _excerpt(fields.get("description"), texts)
    if excerpt:
        summary["excerpt"] = excerpt
    return summary


def _excerpt(description, texts: list[str]) -> str | None:
    """
    Returns up to 200 characters of the description as plain text.

    The excerpt starts shortly before the first search text found in the description.
    It starts at the beginning when the description has none of them.
    """
    if not isinstance(description, str):
        return None
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", description)).split())
    text = re.sub(r" ([.,;:!?])", r"\1", text)
    if len(text) <= _EXCERPT_LENGTH:
        return text or None
    positions = [p for p in (text.lower().find(t.lower()) for t in texts) if p >= 0]
    start = max(min(positions) - _EXCERPT_LENGTH // 4, 0) if positions else 0
    start = min(start, len(text) - _EXCERPT_LENGTH)
    excerpt = text[start:start + _EXCERPT_LENGTH]
    return ("..." if start else "") + excerpt + ("..." if start + _EXCERPT_LENGTH < len(text) else "")


def _get_pages(jama_client, params: dict, limit: int) -> tuple[list[dict], int]:
    """
    Returns the first `limit` items of a search and the total number of matches.

    A client that has a `search_abstract_items` method, such as MockJamaClient, answers instead of Jama.
    """
    if hasattr(jama_client, "search_abstract_items"):
        return jama_client.search_abstract_items(params, limit)

    core = _require_core(jama_client)
    items: list[dict] = []
    while True:
        page_params = {**params, "startAt": len(items), "maxResults": max(min(_PAGE_SIZE, limit - len(items)), 1)}
        try:
            response = core.get("abstractitems", params=page_params)
        except Exception as err:
            raise APIException(str(err))
        if response.status_code != 200:
            try:
                message = response.json()["meta"]["message"]
            except Exception:
                message = response.reason
            raise APIException(f"Jama returned {response.status_code} for the search: {message}", status_code=response.status_code)

        payload = response.json()
        page_data = payload.get("data") or []
        total = ((payload.get("meta") or {}).get("pageInfo") or {}).get("totalResults", len(items) + len(page_data))
        items.extend(page_data)
        if not page_data or len(items) >= min(limit, total):
            return items[:limit], total
