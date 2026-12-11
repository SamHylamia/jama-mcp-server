"""Helpers for reading Jama reviews and their comments.

Jama serves reviews from its labs API at `/rest/labs/reviews`, not from `/rest/v1`.
py_jama_rest_client has no review methods, and its Core prefixes every path with `/rest/v1/`.
We therefore request `../labs/<path>` through that Core, as attachments.py does for files.
The HTTP library resolves the `..`, so the request reaches `/rest/labs/<path>` with the same token.

The number in a review key is the review's API ID: `REV-642` is review 642.

Jama returns the list of a project's reviews to any user who can read the project.
It returned the details of a review only to that review's moderator when we tested it.
Other users got a 403, even for reviews they could open in the browser.
"""

import logging
import re

from py_jama_rest_client.client import APIException, ResourceNotFoundException

from .attachments import _require_core, find_embedded_files
from .comments import _user_name

logger = logging.getLogger(__name__)

_PAGE_SIZE = 50
_REVIEW_KEY = re.compile(r"\bREV-(\d+)", re.IGNORECASE)


class ReviewAccessDenied(APIException):
    """Jama refused to return a review's details to the API user."""


def parse_review_id(review: str) -> str:
    """
    Returns the numeric review ID for a review key, a numeric ID or a review URL.

    `REV-642`, `642` and `https://host/review.req#/r:REV-642,V1` all give `"642"`.
    """
    review = str(review).strip()
    if review.isdigit():
        return review
    match = _REVIEW_KEY.search(review)
    if not match:
        raise ValueError(f"'{review}' is not a review key (e.g. REV-642), a numeric review ID or a review URL.")
    return match.group(1)


def review_url(review_key: str, base_url: str | None) -> str | None:
    """Returns the browser URL of a review, or None when the Jama URL is unknown."""
    if not base_url or not review_key:
        return None
    return f"{base_url.rstrip('/')}/review.req#/r:{review_key}"


def list_reviews(
    jama_client,
    project_id: str,
    item_id: str | None = None,
    moderated_by_me: bool = False,
    base_url: str | None = None,
) -> list[dict]:
    """
    Returns summaries of a project's reviews, newest first.

    `item_id` keeps the reviews that contain that item in any revision.
    `moderated_by_me` keeps the reviews the API user moderates.
    """
    params = {"project": project_id, "include": "data.createdBy"}
    if item_id is not None:
        params["item"] = item_id
    if moderated_by_me:
        params["moderatorUser"] = _current_user_id(jama_client)
    reviews, linked = _get_list(jama_client, "reviews", params)
    users = linked.get("users") or {}
    reviews = sorted(reviews, key=lambda review: review.get("id") or 0, reverse=True)
    return [_summarize_review(review, users, base_url) for review in reviews]


def get_review(jama_client, review_id: str, revision: int | None = None, base_url: str | None = None) -> dict:
    """
    Returns a review with its revisions, plus the progress, participants and items of one revision.

    `revision` is a revision number, as Jama shows it (`V2` is 2).
    The latest revision is used when it is None.
    """
    review, linked = _get_one(jama_client, f"reviews/{review_id}", {"include": "data.createdBy"})
    result = _summarize_review(review, linked.get("users") or {}, base_url)

    revisions = _list_revisions(jama_client, review_id)
    result["revisions"] = [_summarize_revision(r) for r in revisions]
    chosen = _pick_revision(revisions, revision, result["key"])
    if chosen is None:
        return result

    path = f"reviews/{review_id}/revisions/{chosen['id']}"
    progress, _ = _get_one(jama_client, f"{path}/progress")
    participants, linked = _get_list(jama_client, f"{path}/participants", {"include": "data.user"})
    items, _ = _get_list(jama_client, f"{path}/revisionitems")
    users = linked.get("users") or {}

    result["revision"] = chosen.get("sequence")
    result["progress"] = _snake_case_keys(
        {key: value for key, value in progress.items() if key not in ("review", "revision", "endDate")}
    )
    result["participants"] = [
        {
            "name": _user_name(p.get("user"), users),
            "role": p.get("reviewerRole"),
            "finished": p.get("finished"),
            "approved": p.get("approved"),
            "approved_count": p.get("approvedCount"),
            "rejected_count": p.get("rejectedCount"),
            "reviewed_count": p.get("reviewedCount"),
        }
        for p in participants
    ]
    result["items"] = [
        {
            "id": i.get("item"),
            "name": i.get("itemName"),
            "comment_count": i.get("commentCount"),
            "approved_count": i.get("approvalCount"),
            "rejected_count": i.get("rejectedCount"),
            "reviewed_count": i.get("reviewedCount"),
        }
        for i in items
    ]
    return result


def get_review_comments(
    jama_client,
    review_id: str,
    item_id: str | None = None,
    revision: int | None = None,
    base_url: str | None = None,
) -> dict:
    """
    Returns a review's comments, oldest first, with the review's key, name and URL.

    `item_id` keeps the comments made on that item.
    `revision` keeps the comments made in that revision number.
    """
    review, _ = _get_one(jama_client, f"reviews/{review_id}")
    comments, linked = _get_list(jama_client, f"reviews/{review_id}/comments", {"include": "data.user"})
    users = linked.get("users") or {}
    revisions = _list_revisions(jama_client, review_id)
    numbers = {r.get("id"): r.get("sequence") for r in revisions}

    if revision is not None:
        chosen = _pick_revision(revisions, revision, review.get("reviewKey"))
        comments = [c for c in comments if c.get("revision") == chosen["id"]]
    if item_id is not None:
        comments = [c for c in comments if str(c.get("itemId")) == str(item_id)]
    comments = sorted(comments, key=lambda comment: comment.get("id") or 0)

    item_names = _item_names(jama_client, review_id, comments)
    return {
        "key": review.get("reviewKey"),
        "name": review.get("name"),
        "url": review_url(review.get("reviewKey"), base_url),
        "total": len(comments),
        "comments": [_summarize_comment(c, users, numbers, item_names, base_url) for c in comments],
    }


def _item_names(jama_client, review_id: str, comments: list[dict]) -> dict:
    """Returns the names of the items the comments are on, keyed by item ID."""
    names: dict = {}
    wanted = {c["itemId"] for c in comments if c.get("itemId") is not None}
    for revision_id in sorted({c.get("revision") for c in comments if c.get("itemId") is not None}, reverse=True):
        if wanted <= names.keys():
            break
        items, _ = _get_list(jama_client, f"reviews/{review_id}/revisions/{revision_id}/revisionitems")
        for item in items:
            names.setdefault(item.get("item"), item.get("itemName"))
    return names


def _summarize_comment(comment: dict, users: dict, numbers: dict, item_names: dict, base_url: str | None) -> dict:
    body = comment.get("commentText")
    summary = {
        "id": comment.get("id"),
        "author": _user_name(comment.get("user"), users),
        "comment_type": comment.get("commentType"),
        "status": comment.get("status"),
        "revision": numbers.get(comment.get("revision")),
        "body": body,
    }
    item_id = comment.get("itemId")
    if item_id is not None:
        summary["item"] = {"id": item_id, "name": item_names.get(item_id)}
    embedded = find_embedded_files({"fields": {"body": body}}, base_url=base_url)
    if embedded:
        summary["embedded_files"] = [{k: v for k, v in f._asdict().items() if k != "field"} for f in embedded]
    return summary


def _summarize_review(review: dict, users: dict, base_url: str | None) -> dict:
    latest = review.get("latestRevision") or {}
    return {
        "id": review.get("id"),
        "key": review.get("reviewKey"),
        "name": review.get("name"),
        "status": (latest.get("status") or {}).get("name"),
        "latest_revision": latest.get("sequence"),
        "start_date": latest.get("startDate"),
        "end_date": latest.get("endDate"),
        "created_by": _user_name(review.get("createdBy"), users),
        "created_date": review.get("createdDate"),
        "finalized": review.get("finalized"),
        "project_id": review.get("project"),
        "url": review_url(review.get("reviewKey"), base_url),
    }


def _summarize_revision(revision: dict) -> dict:
    return {
        "revision": revision.get("sequence"),
        "status": (revision.get("status") or {}).get("name"),
        "start_date": revision.get("startDate"),
        "end_date": revision.get("endDate"),
        "baseline_id": revision.get("baseline"),
    }


def _list_revisions(jama_client, review_id: str) -> list[dict]:
    revisions, _ = _get_list(jama_client, f"reviews/{review_id}/revisions")
    return sorted(revisions, key=lambda revision: revision.get("sequence") or 0)


def _pick_revision(revisions: list[dict], number: int | None, review_key: str | None) -> dict | None:
    """Returns the revision with that number, or the latest one when `number` is None."""
    if not revisions:
        if number is None:
            return None
        raise ValueError(f"Review {review_key} has no revisions.")
    if number is None:
        return revisions[-1]
    for revision in revisions:
        if revision.get("sequence") == number:
            return revision
    available = ", ".join(str(r.get("sequence")) for r in revisions)
    raise ValueError(f"Review {review_key} has no revision {number}. It has: {available}.")


def _current_user_id(jama_client) -> int:
    return jama_client.get_current_user()["id"]


def _snake_case(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _snake_case_keys(value):
    if isinstance(value, dict):
        return {_snake_case(key): _snake_case_keys(inner) for key, inner in value.items()}
    return value


def _get_one(jama_client, path: str, params: dict | None = None) -> tuple[dict, dict]:
    """Returns the `data` object and the `linked` map of one labs resource."""
    if hasattr(jama_client, "get_labs"):
        return jama_client.get_labs(path, params or {})
    payload = _request(jama_client, path, params or {})
    return payload.get("data") or {}, payload.get("linked") or {}


def _get_list(jama_client, path: str, params: dict | None = None) -> tuple[list[dict], dict]:
    """
    Returns every page of a labs list, with the `linked` maps of the pages merged.

    A client that has a `get_labs` method, such as MockJamaClient, answers instead of Jama.
    """
    if hasattr(jama_client, "get_labs"):
        return jama_client.get_labs(path, params or {})

    data: list[dict] = []
    linked: dict = {}
    start_index = 0
    while True:
        page_params = {**(params or {}), "startAt": start_index, "maxResults": _PAGE_SIZE}
        payload = _request(jama_client, path, page_params)
        page_data = payload.get("data") or []
        data.extend(page_data)
        for kind, entries in (payload.get("linked") or {}).items():
            linked.setdefault(kind, {}).update(entries)
        page_info = (payload.get("meta") or {}).get("pageInfo") or {}
        start_index += len(page_data)
        if not page_data or start_index >= page_info.get("totalResults", 0):
            return data, linked


def _request(jama_client, path: str, params: dict) -> dict:
    core = _require_core(jama_client)
    try:
        response = core.get(f"../labs/{path}", params=params)
    except Exception as err:
        raise APIException(str(err))
    if response.status_code == 200:
        return response.json()

    try:
        message = response.json()["meta"]["message"]
    except Exception:
        message = response.reason
    if response.status_code == 403:
        raise ReviewAccessDenied(
            f"Jama refused access to {path} (403: {message}). "
            "Jama's API returns a review's details only to users it lets manage that review. "
            "In our tests that was the review's moderator, "
            "even when the API user could open the review in the browser. "
            "get_jama_reviews still lists the review, "
            "and get_jama_reviews(moderated_by_me=True) lists the reviews this user can read.",
            status_code=403,
        )
    if response.status_code == 404:
        raise ResourceNotFoundException(f"{message} (GET {path})", status_code=404)
    raise APIException(f"Jama returned {response.status_code} for GET {path}: {message}", status_code=response.status_code)
