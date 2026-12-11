import pytest
from unittest.mock import MagicMock

# Import the tool functions we want to test
from jama_mcp_server.attachments import AttachmentFile
from jama_mcp_server.server import (
    get_jama_projects,
    get_jama_item,
    get_jama_project_items,
    get_jama_attachment_content,
    get_jama_item_attachments,
    get_jama_item_comments,
)

# --- Test Fixtures ---

@pytest.fixture
def mock_jama_client():
    """Provides a basic mock JamaClient instance."""
    return MagicMock()

@pytest.fixture
def mock_context(mock_jama_client):
    """Provides a simplified mock MCP Context containing the mock JamaClient."""
    mock_ctx = MagicMock()
    # Simulate the structure the tool function expects to find the client
    mock_ctx.request_context.lifespan_context = {"jama_client": mock_jama_client}
    return mock_ctx

# --- Tool Tests for get_jama_projects ---

@pytest.mark.asyncio
async def test_get_jama_projects_success(mock_context, mock_jama_client):
    """Test get_jama_projects returns data from mock client."""
    # Arrange: Configure the mock client's method
    mock_projects_data = [{"id": 1, "name": "Proj A"}, {"id": 2, "name": "Proj B"}]
    mock_jama_client.get_projects.return_value = mock_projects_data

    # Act: Call the tool function
    result = await get_jama_projects(mock_context)

    # Assert: Check the return value and that the mock was called
    assert result == mock_projects_data
    mock_jama_client.get_projects.assert_called_once()

@pytest.mark.asyncio
async def test_get_jama_projects_empty(mock_context, mock_jama_client):
    """Test get_jama_projects returns empty list when client does."""
    # Arrange
    mock_jama_client.get_projects.return_value = []

    # Act
    result = await get_jama_projects(mock_context)

    # Assert
    assert result == []
    mock_jama_client.get_projects.assert_called_once()

@pytest.mark.asyncio
async def test_get_jama_projects_error(mock_context, mock_jama_client):
    """Test get_jama_projects propagates exceptions from the client."""
    # Arrange: Configure the mock client to raise an error
    mock_jama_client.get_projects.side_effect = ConnectionError("API unavailable")

    # Act & Assert: Check that the exception is raised
    with pytest.raises(ConnectionError, match="API unavailable"):
        await get_jama_projects(mock_context)

    # Assert: Check the mock was still called
    mock_jama_client.get_projects.assert_called_once()
# --- Tool Tests for get_jama_item ---

@pytest.mark.asyncio
async def test_get_jama_item_success(mock_context, mock_jama_client):
    """Test get_jama_item returns data for a specific ID."""
    # Arrange
    item_id_to_test = "123"
    mock_item_data = {"id": 123, "name": "Item 123"}
    mock_jama_client.get_item.return_value = mock_item_data

    # Act
    result = await get_jama_item(item_id=item_id_to_test, ctx=mock_context)

    # Assert
    assert result == {**mock_item_data, "embedded_files": []}
    mock_jama_client.get_item.assert_called_once_with(item_id_to_test)

@pytest.mark.asyncio
async def test_get_jama_item_not_found(mock_context, mock_jama_client):
    """Test get_jama_item returns None when client returns None."""
    # Arrange
    item_id_to_test = "999"
    mock_jama_client.get_item.return_value = None # Simulate client returning None

    # Act
    result = await get_jama_item(item_id=item_id_to_test, ctx=mock_context)

    # Assert
    assert result is None
    mock_jama_client.get_item.assert_called_once_with(item_id_to_test)

@pytest.mark.asyncio
async def test_get_jama_item_error(mock_context, mock_jama_client):
    """Test get_jama_item propagates exceptions from the client."""
    # Arrange
    item_id_to_test = "123"
    mock_jama_client.get_item.side_effect = TimeoutError("Request timed out")

    # Act & Assert
    with pytest.raises(TimeoutError, match="Request timed out"):
        await get_jama_item(item_id=item_id_to_test, ctx=mock_context)

    # Assert
    mock_jama_client.get_item.assert_called_once_with(item_id_to_test)


@pytest.mark.asyncio
async def test_get_jama_item_by_document_key(mock_context, mock_jama_client):
    """Test get_jama_item looks up a documentKey and fetches the matching item."""
    mock_jama_client.get_abstract_items.return_value = [{"id": 123, "documentKey": "ABC-REQ-12", "type": "items"}]
    mock_jama_client.get_item.return_value = {"id": 123, "fields": {}}

    result = await get_jama_item(item_id="abc-req-12", ctx=mock_context)

    assert result["id"] == 123
    mock_jama_client.get_abstract_items.assert_called_once_with(document_key=["abc-req-12"])
    mock_jama_client.get_item.assert_called_once_with("123")

@pytest.mark.asyncio
async def test_get_jama_item_unknown_document_key(mock_context, mock_jama_client):
    """Test get_jama_item raises when only a non-item (e.g. an attachment) has the documentKey."""
    mock_jama_client.get_abstract_items.return_value = [{"id": 5, "documentKey": "ABC-REQ-99", "type": "attachments"}]

    with pytest.raises(ValueError, match="No Jama item with ID or documentKey 'ABC-REQ-99'"):
        await get_jama_item(item_id="ABC-REQ-99", ctx=mock_context)
    mock_jama_client.get_item.assert_not_called()

@pytest.mark.asyncio
async def test_get_jama_item_attachments_by_document_key(mock_context, mock_jama_client):
    """Test item tools other than get_jama_item also accept a documentKey."""
    mock_jama_client.get_abstract_items.return_value = [{"id": 1001, "documentKey": "ABC-REQ-12", "type": "items"}]
    mock_jama_client.list_item_attachments.return_value = []

    await get_jama_item_attachments(item_id="ABC-REQ-12", ctx=mock_context)

    mock_jama_client.list_item_attachments.assert_called_once_with("1001")


# --- Tool Tests for get_jama_project_items ---

@pytest.mark.asyncio
async def test_get_jama_project_items_success(mock_context, mock_jama_client):
    """Test get_jama_project_items returns items for a project."""
    # Arrange
    project_id_to_test = "1"
    mock_items_data = [{"id": 10, "name": "Item A"}, {"id": 11, "name": "Item B"}]
    mock_jama_client.get_items.return_value = mock_items_data

    # Act
    result = await get_jama_project_items(project_id=project_id_to_test, ctx=mock_context)

    # Assert
    assert result == mock_items_data
    mock_jama_client.get_items.assert_called_once_with(project_id=project_id_to_test)

@pytest.mark.asyncio
async def test_get_jama_project_items_empty(mock_context, mock_jama_client):
    """Test get_jama_project_items returns empty list when client does."""
    # Arrange
    project_id_to_test = "2"
    mock_jama_client.get_items.return_value = [] # Simulate empty list from client

    # Act
    result = await get_jama_project_items(project_id=project_id_to_test, ctx=mock_context)

    # Assert
    assert result == []
    mock_jama_client.get_items.assert_called_once_with(project_id=project_id_to_test)

@pytest.mark.asyncio
async def test_get_jama_project_items_error(mock_context, mock_jama_client):
    """Test get_jama_project_items propagates exceptions from the client."""
    # Arrange
    project_id_to_test = "1"
    mock_jama_client.get_items.side_effect = ValueError("Invalid Project ID format")

    # Act & Assert
    with pytest.raises(ValueError, match="Invalid Project ID format"):
        await get_jama_project_items(project_id=project_id_to_test, ctx=mock_context)

    # Assert
    mock_jama_client.get_items.assert_called_once_with(project_id=project_id_to_test)


# --- Tool Tests for get_jama_item_attachments ---

@pytest.mark.asyncio
async def test_get_jama_item_attachments_success(mock_context, mock_jama_client):
    """Test get_jama_item_attachments resolves the REST attachment id for an item."""
    from jama_mcp_server.attachments import AttachmentInfo

    item_id_to_test = "1001"
    mock_jama_client.list_item_attachments.return_value = [
        AttachmentInfo(id=2001, file_name="diagram.png", mime_type="image/png", file_size=2048)
    ]

    result = await get_jama_item_attachments(item_id=item_id_to_test, ctx=mock_context)

    assert result == [{"id": 2001, "file_name": "diagram.png", "mime_type": "image/png", "file_size": 2048}]
    mock_jama_client.list_item_attachments.assert_called_once_with(item_id_to_test)


# --- Tool Tests for get_jama_item embedded files ---

PASTED_IMAGE_URL = "https://example.jamacloud.com/attachment/5001/image-pasted-1.png"
LINKED_PDF_URL = "https://example.jamacloud.com/attachment/5002/spec%20v2.pdf"
ITEM_WITH_EMBEDDED_FILES = {
    "id": 1002,
    "fields": {
        "name": "Sample item",
        "description": (
            '<p><a href="https://example.jamacloud.com/perspective.req?docId=1&amp;projectId=1">other item</a></p>'
            f'<p><img alt="block diagram" height="301" src="{PASTED_IMAGE_URL}" width="373" /></p>'
            f'<p><a href="{LINKED_PDF_URL}">spec</a></p>'
        ),
        "rationale$123": f'<img src="{PASTED_IMAGE_URL}" />',
    },
}


@pytest.mark.asyncio
async def test_get_jama_item_lists_embedded_files(mock_context, mock_jama_client):
    """Test get_jama_item lists rich-text file references, skipping non-attachment links and duplicates."""
    mock_jama_client.get_item.return_value = ITEM_WITH_EMBEDDED_FILES

    result = await get_jama_item(item_id="1002", ctx=mock_context)

    assert result["embedded_files"] == [
        {"field": "description", "url": PASTED_IMAGE_URL, "file_name": "image-pasted-1.png", "kind": "image", "alt": "block diagram"},
        {"field": "description", "url": LINKED_PDF_URL, "file_name": "spec v2.pdf", "kind": "link", "alt": None},
    ]
    mock_jama_client.get_embedded_file.assert_not_called()


@pytest.mark.asyncio
async def test_get_jama_item_resolves_relative_urls(mock_context, mock_jama_client, monkeypatch):
    """Test get_jama_item resolves relative rich-text URLs against JAMA_URL."""
    monkeypatch.setenv("JAMA_URL", "https://example.jamacloud.com")
    mock_jama_client.get_item.return_value = {"id": 1, "fields": {"description": '<img src="/attachment/5/a.png" />'}}

    result = await get_jama_item(item_id="1", ctx=mock_context)

    assert result["embedded_files"][0]["url"] == "https://example.jamacloud.com/attachment/5/a.png"


@pytest.mark.asyncio
async def test_get_jama_item_include_images_inlines_images_only(mock_context, mock_jama_client):
    """Test get_jama_item(include_images=True) returns the item plus its images, but not linked files."""
    from mcp.types import CallToolResult, ImageContent

    mock_jama_client.get_item.return_value = ITEM_WITH_EMBEDDED_FILES
    mock_jama_client.get_embedded_file.return_value = AttachmentFile(
        content=b"\x89PNG\r\n\x1a\nfakepngbytes", content_type="image/png", filename="image-pasted-1.png"
    )

    result = await get_jama_item(item_id="1002", ctx=mock_context, include_images=True)

    assert isinstance(result, CallToolResult)
    assert result.structuredContent["embedded_files"][0]["url"] == PASTED_IMAGE_URL
    assert [type(c).__name__ for c in result.content] == ["TextContent", "TextContent", "ImageContent"]
    assert isinstance(result.content[2], ImageContent)
    mock_jama_client.get_embedded_file.assert_called_once_with(PASTED_IMAGE_URL)


@pytest.mark.asyncio
async def test_get_jama_item_include_images_caps_count(mock_context, mock_jama_client, monkeypatch):
    """Test get_jama_item(include_images=True) notes images beyond the limit instead of fetching them."""
    from jama_mcp_server import server

    monkeypatch.setattr(server, "MAX_INLINE_IMAGES", 1)
    mock_jama_client.get_item.return_value = {
        "id": 1,
        "fields": {"description": '<img src="https://h/attachment/1/a.png" /><img src="https://h/attachment/2/b.png" />'},
    }
    mock_jama_client.get_embedded_file.return_value = AttachmentFile(
        content=b"\x89PNG\r\n\x1a\n", content_type="image/png", filename="a.png"
    )

    result = await get_jama_item(item_id="1", ctx=mock_context, include_images=True)

    assert "over the 1-image limit" in result.content[-1].text
    mock_jama_client.get_embedded_file.assert_called_once_with("https://h/attachment/1/a.png")


# --- Tool Tests for get_jama_attachment_content ---

@pytest.mark.asyncio
async def test_get_jama_attachment_content_fetches_urls_and_ids_in_one_call(mock_context, mock_jama_client):
    """Test get_jama_attachment_content returns every requested file, each preceded by a label."""
    from mcp.types import BlobResourceContents, EmbeddedResource, ImageContent, TextContent

    mock_jama_client.get_embedded_file.return_value = AttachmentFile(
        content=b"\x89PNG\r\n\x1a\nfakepngbytes", content_type="image/png", filename="image-pasted-1.png"
    )
    mock_jama_client.get_attachment_file.return_value = AttachmentFile(
        content=b"%PDF-1.4 fake pdf bytes", content_type="application/pdf", filename="spec.pdf"
    )

    result = await get_jama_attachment_content(urls=[PASTED_IMAGE_URL], attachment_ids=["702"], ctx=mock_context)

    assert [type(c) for c in result] == [TextContent, ImageContent, TextContent, EmbeddedResource]
    assert result[1].mimeType == "image/png"
    assert isinstance(result[3].resource, BlobResourceContents)
    assert result[3].resource.mimeType == "application/pdf"
    assert "spec.pdf" in result[2].text
    mock_jama_client.get_embedded_file.assert_called_once_with(PASTED_IMAGE_URL)
    mock_jama_client.get_attachment_file.assert_called_once_with("702")


@pytest.mark.asyncio
async def test_get_jama_attachment_content_reports_failures_without_failing_others(mock_context, mock_jama_client):
    """Test a file that can't be fetched becomes an error line, and the rest are still returned."""
    from mcp.types import ImageContent

    mock_jama_client.get_embedded_file.side_effect = [
        ValueError("not found"),
        AttachmentFile(content=b"\x89PNG\r\n\x1a\n", content_type="image/png", filename="b.png"),
    ]

    result = await get_jama_attachment_content(
        urls=["https://h/attachment/1/a.png", "https://h/attachment/2/b.png"], ctx=mock_context
    )

    assert "Failed to fetch https://h/attachment/1/a.png: not found" in result[0].text
    assert isinstance(result[2], ImageContent)


@pytest.mark.asyncio
async def test_get_jama_attachment_content_requires_urls_or_ids(mock_context, mock_jama_client):
    """Test get_jama_attachment_content rejects a call with nothing to fetch."""
    with pytest.raises(ValueError, match="Provide urls and/or attachment_ids"):
        await get_jama_attachment_content(ctx=mock_context)


# --- Tool Tests for get_jama_item_comments ---

@pytest.mark.asyncio
async def test_get_jama_item_comments_groups_threads(mock_context, mock_jama_client):
    """Test replies (including replies to replies) nest under their root, oldest first, with author names."""
    mock_jama_client.list_item_comments.return_value = (
        [
            {"id": 3, "inReplyTo": 2, "createdBy": 7, "createdDate": "2026-01-03", "body": {"text": "<p>c</p>"}},
            {"id": 1, "createdBy": 7, "createdDate": "2026-01-01", "commentType": "GENERAL", "status": "OPEN",
             "body": {"text": f'<p>a</p><img src="{PASTED_IMAGE_URL}" />'}},
            {"id": 2, "inReplyTo": 1, "createdBy": 8, "createdDate": "2026-01-02", "body": {"text": "<p>b</p>"}},
            {"id": 4, "createdBy": 8, "createdDate": "2026-01-04", "body": {"text": "<p>d</p>"}},
            {"id": 5, "inReplyTo": 4, "createdBy": 8, "createdDate": "2026-01-05", "deleted": True, "body": {"text": "x"}},
        ],
        {"7": {"firstName": "Ada", "lastName": "L"}},
    )

    result = await get_jama_item_comments(item_id="123", ctx=mock_context)

    assert [t["id"] for t in result] == [1, 4]
    assert [r["id"] for r in result[0]["replies"]] == [2, 3]
    assert result[0]["replies"][1]["in_reply_to"] == 2
    assert result[1]["replies"] == []
    assert result[0]["author"] == "Ada L"
    assert result[0]["replies"][0]["author"] == "8"
    assert result[0]["embedded_files"][0]["url"] == PASTED_IMAGE_URL
    assert "embedded_files" not in result[1]
    mock_jama_client.list_item_comments.assert_called_once_with("123")


@pytest.mark.asyncio
async def test_get_jama_item_comments_orphan_reply_becomes_root(mock_context, mock_jama_client):
    """Test a reply whose parent isn't returned is shown as its own thread."""
    mock_jama_client.list_item_comments.return_value = (
        [{"id": 9, "inReplyTo": 99, "createdBy": 1, "createdDate": "2026-01-01", "body": {"text": "hi"}}],
        {},
    )

    result = await get_jama_item_comments(item_id="123", ctx=mock_context)

    assert [t["id"] for t in result] == [9]
    assert result[0]["in_reply_to"] == 99


# --- Tool Tests for the review tools ---

REVIEW = {
    "id": 642, "reviewKey": "REV-642", "name": "Sample review", "project": 5, "createdBy": 7,
    "createdDate": "2026-01-10T08:00:00Z", "finalized": False,
    "latestRevision": {"id": 20, "sequence": 2, "status": {"id": 2, "name": "In Progress"},
                       "startDate": "2026-01-10T09:00:00Z", "endDate": "2026-01-17T16:00:00Z"},
}
REVISIONS = [
    {"id": 20, "sequence": 2, "status": {"name": "In Progress"}, "baseline": 31},
    {"id": 10, "sequence": 1, "status": {"name": "Completed"}, "baseline": 30},
]
REVIEW_USERS = {"users": {"7": {"firstName": "Ada", "lastName": "L"}}}


def labs_answers(answers):
    """Returns a `get_labs` stand-in that answers each path from `answers` and records the calls."""
    def get_labs(path, params):
        return answers[path]
    return MagicMock(side_effect=get_labs)


@pytest.mark.parametrize("review", ["REV-642", "rev-642", " 642 ", "https://x.jamacloud.com/review.req#/r:REV-642,V1"])
def test_parse_review_id_accepts_key_id_and_url(review):
    """Test a review key, a numeric ID and a review URL all give the numeric review ID."""
    from jama_mcp_server.reviews import parse_review_id

    assert parse_review_id(review) == "642"


def test_parse_review_id_rejects_other_text():
    """Test text without a review key or number is rejected with a message that shows the formats."""
    from jama_mcp_server.reviews import parse_review_id

    with pytest.raises(ValueError, match="REV-642"):
        parse_review_id("ABC-REQ-12")


@pytest.mark.asyncio
async def test_get_jama_reviews_filters_and_limits(mock_context, mock_jama_client, monkeypatch):
    """Test get_jama_reviews returns the newest matches first and counts all of them in `total`."""
    from jama_mcp_server.server import get_jama_reviews

    monkeypatch.setenv("JAMA_URL", "https://example.jamacloud.com")
    done = {**REVIEW, "id": 5, "reviewKey": "REV-5", "latestRevision": {"sequence": 1, "status": {"name": "Completed"}}}
    older = {**REVIEW, "id": 640, "reviewKey": "REV-640", "name": "Other review"}
    mock_jama_client.get_labs = labs_answers({"reviews": ([done, older, REVIEW], REVIEW_USERS)})

    result = await get_jama_reviews(project_id="5", ctx=mock_context, status="in progress", limit=1)

    assert result["total"] == 2
    assert [r["key"] for r in result["reviews"]] == ["REV-642"]
    assert result["reviews"][0] == {
        "id": 642, "key": "REV-642", "name": "Sample review", "status": "In Progress", "latest_revision": 2,
        "start_date": "2026-01-10T09:00:00Z", "end_date": "2026-01-17T16:00:00Z", "created_by": "Ada L",
        "created_date": "2026-01-10T08:00:00Z", "finalized": False, "project_id": 5,
        "url": "https://example.jamacloud.com/review.req#/r:REV-642",
    }
    mock_jama_client.get_labs.assert_called_once_with("reviews", {"project": "5", "include": "data.createdBy"})


@pytest.mark.asyncio
async def test_get_jama_reviews_passes_item_and_moderator(mock_context, mock_jama_client):
    """Test get_jama_reviews resolves a documentKey and asks Jama for the API user's own reviews."""
    from jama_mcp_server.server import get_jama_reviews

    mock_jama_client.get_abstract_items.return_value = [{"id": 123, "documentKey": "ABC-REQ-12", "type": "items"}]
    mock_jama_client.get_current_user.return_value = {"id": 9}
    mock_jama_client.get_labs = labs_answers({"reviews": ([], {})})

    result = await get_jama_reviews(project_id="5", ctx=mock_context, item_id="ABC-REQ-12", moderated_by_me=True)

    assert result == {"total": 0, "reviews": []}
    mock_jama_client.get_labs.assert_called_once_with(
        "reviews", {"project": "5", "include": "data.createdBy", "item": "123", "moderatorUser": 9}
    )


@pytest.mark.asyncio
async def test_get_jama_review_details_latest_revision(mock_context, mock_jama_client):
    """Test get_jama_review accepts a URL and details the latest revision."""
    from jama_mcp_server.server import get_jama_review

    mock_jama_client.get_labs = labs_answers({
        "reviews/642": (REVIEW, REVIEW_USERS),
        "reviews/642/revisions": (REVISIONS, {}),
        "reviews/642/revisions/20/progress": (
            {"review": 642, "revision": 20, "endDate": "x", "approvalStatus": {"notReviewed": 3}}, {}),
        "reviews/642/revisions/20/participants": (
            [{"user": 7, "reviewerRole": "Approver", "finished": True, "approved": True,
              "approvedCount": 3, "rejectedCount": 0, "reviewedCount": 3}], REVIEW_USERS),
        "reviews/642/revisions/20/revisionitems": (
            [{"item": 99, "itemName": "Sample item", "commentCount": 2, "approvalCount": 1,
              "rejectedCount": 0, "reviewedCount": 1, "votes": 0}], {}),
    })

    result = await get_jama_review(review_id="https://x.jamacloud.com/review.req#/r:REV-642", ctx=mock_context)

    assert result["key"] == "REV-642"
    assert [r["revision"] for r in result["revisions"]] == [1, 2]
    assert result["revision"] == 2
    assert result["progress"] == {"approval_status": {"not_reviewed": 3}}
    assert result["participants"] == [{
        "name": "Ada L", "role": "Approver", "finished": True, "approved": True,
        "approved_count": 3, "rejected_count": 0, "reviewed_count": 3,
    }]
    assert result["items"] == [{
        "id": 99, "name": "Sample item", "comment_count": 2,
        "approved_count": 1, "rejected_count": 0, "reviewed_count": 1,
    }]


@pytest.mark.asyncio
async def test_get_jama_review_unknown_revision(mock_context, mock_jama_client):
    """Test get_jama_review names the revisions that exist when asked for one that doesn't."""
    from jama_mcp_server.server import get_jama_review

    mock_jama_client.get_labs = labs_answers({
        "reviews/642": (REVIEW, {}),
        "reviews/642/revisions": (REVISIONS, {}),
    })

    with pytest.raises(ValueError, match="REV-642 has no revision 7. It has: 1, 2."):
        await get_jama_review(review_id="REV-642", ctx=mock_context, revision=7)


@pytest.mark.asyncio
async def test_get_jama_review_comments_names_items_and_revisions(mock_context, mock_jama_client):
    """Test review comments come oldest first with author, revision number and item name."""
    from jama_mcp_server.server import get_jama_review_comments

    mock_jama_client.get_labs = labs_answers({
        "reviews/642": (REVIEW, {}),
        "reviews/642/revisions": (REVISIONS, {}),
        "reviews/642/comments": (
            [
                {"id": 3, "revision": 20, "commentType": "GENERAL", "status": "OPEN", "user": 8,
                 "commentText": f'<img src="{PASTED_IMAGE_URL}" />', "itemId": 99},
                {"id": 1, "revision": 10, "commentType": "GENERAL", "status": "OPEN", "user": 7, "commentText": "Welcome"},
                {"id": 2, "revision": 10, "commentType": "PROPOSED_CHANGE", "status": "COMPLETED", "user": 7,
                 "commentText": "shall", "itemId": 98},
            ],
            REVIEW_USERS,
        ),
        "reviews/642/revisions/20/revisionitems": ([{"item": 99, "itemName": "Sample item"}], {}),
        "reviews/642/revisions/10/revisionitems": ([{"item": 98, "itemName": "Removed item"}], {}),
    })

    result = await get_jama_review_comments(review_id="REV-642", ctx=mock_context)

    assert (result["key"], result["name"], result["total"]) == ("REV-642", "Sample review", 3)
    assert [c["id"] for c in result["comments"]] == [1, 2, 3]
    assert result["comments"][0] == {
        "id": 1, "author": "Ada L", "comment_type": "GENERAL", "status": "OPEN", "revision": 1, "body": "Welcome",
    }
    assert result["comments"][1]["item"] == {"id": 98, "name": "Removed item"}
    assert result["comments"][2]["item"] == {"id": 99, "name": "Sample item"}
    assert result["comments"][2]["author"] == "8"
    assert result["comments"][2]["embedded_files"][0]["url"] == PASTED_IMAGE_URL


@pytest.mark.asyncio
async def test_get_jama_review_comments_filters_by_item_and_revision(mock_context, mock_jama_client):
    """Test the item and revision filters keep only the matching comments."""
    from jama_mcp_server.server import get_jama_review_comments

    mock_jama_client.get_labs = labs_answers({
        "reviews/642": (REVIEW, {}),
        "reviews/642/revisions": (REVISIONS, {}),
        "reviews/642/comments": (
            [
                {"id": 1, "revision": 10, "user": 7, "commentText": "a", "itemId": 99},
                {"id": 2, "revision": 20, "user": 7, "commentText": "b", "itemId": 99},
                {"id": 3, "revision": 20, "user": 7, "commentText": "c", "itemId": 98},
            ],
            {},
        ),
        "reviews/642/revisions/20/revisionitems": ([{"item": 99, "itemName": "Sample item"}], {}),
    })

    result = await get_jama_review_comments(review_id="642", ctx=mock_context, item_id="99", revision=2)

    assert [c["id"] for c in result["comments"]] == [2]
    assert result["total"] == 1


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self.reason = "reason"
        self._payload = payload

    def json(self):
        return self._payload


class FakeJamaClient:
    """Stands in for the real JamaClient: it has the private Core, and no `get_labs`."""
    def __init__(self, core):
        self._JamaClient__core = core


def test_labs_list_follows_pages_on_the_labs_api():
    """Test a labs list is read page by page from `../labs/`, with the linked users merged."""
    from jama_mcp_server.reviews import _get_list

    core = MagicMock()
    core.get.side_effect = [
        FakeResponse(200, {"meta": {"pageInfo": {"totalResults": 3}}, "data": [{"id": 1}, {"id": 2}],
                           "linked": {"users": {"7": {"id": 7}}}}),
        FakeResponse(200, {"meta": {"pageInfo": {"totalResults": 3}}, "data": [{"id": 3}],
                           "linked": {"users": {"8": {"id": 8}}}}),
    ]

    data, linked = _get_list(FakeJamaClient(core), "reviews", {"project": "5"})

    assert [d["id"] for d in data] == [1, 2, 3]
    assert set(linked["users"]) == {"7", "8"}
    assert core.get.call_args_list[1].args == ("../labs/reviews",)
    assert core.get.call_args_list[1].kwargs == {"params": {"project": "5", "startAt": 2, "maxResults": 50}}


def test_labs_403_explains_the_moderator_limit():
    """Test a 403 from Jama becomes an error that tells the agent how to find readable reviews."""
    from jama_mcp_server.reviews import ReviewAccessDenied, _get_one

    core = MagicMock()
    core.get.return_value = FakeResponse(403, {"meta": {"message": "You do not have permission to perform this action"}})

    with pytest.raises(ReviewAccessDenied, match="moderated_by_me=True") as error:
        _get_one(FakeJamaClient(core), "reviews/642")
    assert "You do not have permission" in str(error.value)


def test_labs_404_carries_jamas_message():
    """Test a 404 from Jama is raised with Jama's own message."""
    from py_jama_rest_client.client import ResourceNotFoundException
    from jama_mcp_server.reviews import _get_one

    core = MagicMock()
    core.get.return_value = FakeResponse(404, {"meta": {"message": "Review with ID 999999 does not exist."}})

    with pytest.raises(ResourceNotFoundException, match="Review with ID 999999 does not exist."):
        _get_one(FakeJamaClient(core), "reviews/999999")


# --- Tool Tests for search_jama_items ---

ITEM_TYPES = [
    {"id": 13, "typeKey": "ATT", "display": "Attachment"},
    {"id": 11, "typeKey": "SYSR", "display": "System Requirement"},
    {"id": 12, "typeKey": "SUBR", "display": "Subsystem Requirement"},
    {"id": 14, "typeKey": "VER", "display": "Verification"},
]
FOUND_ITEM = {
    "id": 1003, "documentKey": "ABC-SUBR-7", "itemType": 12, "project": 5,
    "modifiedDate": "2026-12-09T10:00:00.000+0000",
    "fields": {"name": "Voltage limit", "description": "<p>The unit shall report the&nbsp;<b>voltage</b>.</p>"},
}


@pytest.mark.asyncio
async def test_search_jama_items_builds_query_and_summarizes(mock_context, mock_jama_client):
    """Test search_jama_items sends Jama's parameters and returns short summaries with the total."""
    from jama_mcp_server.server import search_jama_items

    mock_jama_client.get_item_types.return_value = ITEM_TYPES
    mock_jama_client.search_abstract_items.return_value = ([FOUND_ITEM], 12)

    result = await search_jama_items(
        ctx=mock_context, text=" voltage ", project_id="5", item_types=["requirement", "VER", "13"],
        modified_since="2026-12-01", sort_by="modifiedDate.desc", limit=1,
    )

    assert result == {"total": 12, "items": [{
        "id": 1003, "document_key": "ABC-SUBR-7", "name": "Voltage limit", "item_type": "Subsystem Requirement",
        "project_id": 5, "modified_date": "2026-12-09T10:00:00.000+0000",
        "excerpt": "The unit shall report the voltage.",
    }]}
    mock_jama_client.search_abstract_items.assert_called_once_with(
        {"contains": ["voltage"], "project": "5", "itemType": [11, 12, 14, 13],
         "modifiedDate": "2026-12-01T00:00:00Z", "sortBy": "modifiedDate.desc"},
        1,
    )


@pytest.mark.asyncio
async def test_search_jama_items_accepts_several_texts(mock_context, mock_jama_client):
    """Test a list of texts is passed on whole, and a full datetime is left as given."""
    from jama_mcp_server.server import search_jama_items

    mock_jama_client.get_item_types.return_value = ITEM_TYPES
    mock_jama_client.search_abstract_items.return_value = ([], 0)

    result = await search_jama_items(
        ctx=mock_context, text=["voltage", "current"], modified_since="2026-12-01T08:00:00Z"
    )

    assert result == {"total": 0, "items": []}
    mock_jama_client.search_abstract_items.assert_called_once_with(
        {"contains": ["voltage", "current"], "modifiedDate": "2026-12-01T08:00:00Z"}, 20
    )


@pytest.mark.asyncio
async def test_search_jama_items_unknown_item_type_lists_the_types(mock_context, mock_jama_client):
    """Test an item type that matches nothing is rejected with the names and keys that exist."""
    from jama_mcp_server.server import search_jama_items

    mock_jama_client.get_item_types.return_value = ITEM_TYPES

    with pytest.raises(ValueError, match=r"No Jama item type matches 'hazard'.*System Requirement \(SYSR\)"):
        await search_jama_items(ctx=mock_context, text="x", item_types=["hazard"])
    mock_jama_client.search_abstract_items.assert_not_called()


@pytest.mark.asyncio
async def test_search_jama_items_requires_a_filter(mock_context, mock_jama_client):
    """Test a search with no filter at all is rejected."""
    from jama_mcp_server.server import search_jama_items

    with pytest.raises(ValueError, match="Provide at least one of"):
        await search_jama_items(ctx=mock_context, text="  ")


def test_search_excerpt_starts_near_the_match():
    """Test a long description is cut to 200 characters around the first search text."""
    from jama_mcp_server.search import _excerpt

    description = "<p>" + "filler " * 100 + "the voltage limit " + "filler " * 100 + "</p>"

    excerpt = _excerpt(description, ["Voltage"])

    assert excerpt.startswith("...") and excerpt.endswith("...")
    assert "voltage limit" in excerpt
    assert len(excerpt) == 206
    assert _excerpt(description, ["absent"]).startswith("filler")
    assert _excerpt(None, ["x"]) is None


def test_search_pages_stop_at_the_limit():
    """Test the search asks Jama only for as many items as the limit needs."""
    from jama_mcp_server.search import _get_pages

    core = MagicMock()
    core.get.side_effect = [
        FakeResponse(200, {"meta": {"pageInfo": {"totalResults": 500}}, "data": [{"id": n} for n in range(50)]}),
        FakeResponse(200, {"meta": {"pageInfo": {"totalResults": 500}}, "data": [{"id": n} for n in range(50, 60)]}),
    ]

    items, total = _get_pages(FakeJamaClient(core), {"contains": ["x"]}, 60)

    assert (len(items), total) == (60, 500)
    assert core.get.call_args_list[1].args == ("abstractitems",)
    assert core.get.call_args_list[1].kwargs == {"params": {"contains": ["x"], "startAt": 50, "maxResults": 10}}


def test_search_error_carries_jamas_message():
    """Test a rejected search is raised with Jama's own message."""
    from py_jama_rest_client.client import APIException
    from jama_mcp_server.search import _get_pages

    core = MagicMock()
    core.get.return_value = FakeResponse(400, {"meta": {"message": "Date range query parameters must be ISO8601 compliant"}})

    with pytest.raises(APIException, match="400 for the search: Date range query parameters"):
        _get_pages(FakeJamaClient(core), {"modifiedDate": "yesterday"}, 20)
