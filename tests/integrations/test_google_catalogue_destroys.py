"""Which Google calls delete what a file holds (`google_catalogue.destroys`): a Sheets batch
carrying a delete request keeps its card; a body the model sent out of shape never crashes the
check."""

from atlas.integrations.google_catalogue import destroys, methods

BATCH = methods()["sheets.spreadsheets.batchUpdate"]


def test_a_batch_with_a_delete_request_among_odd_entries_still_deletes() -> None:
    assert destroys(BATCH, {"requests": [None, 3, "x", {"deleteSheet": {"sheetId": 0}}]})


def test_a_batch_of_odd_entries_with_no_delete_deletes_nothing() -> None:
    assert not destroys(BATCH, {"requests": [None, 3, {"repeatCell": {}}]})
    assert not destroys(BATCH, {"requests": "deleteSheet"})


DOC = methods()["docs.documents.batchUpdate"]
SLIDES = methods()["slides.presentations.batchUpdate"]


def test_a_doc_batch_that_deletes_a_tab_deletes() -> None:
    assert destroys(DOC, {"requests": [{"deleteTab": {"tabId": "t.1"}}]})


def test_a_slides_batch_that_deletes_a_slide_or_shape_deletes() -> None:
    assert destroys(SLIDES, {"requests": [{"deleteObject": {"objectId": "slide_2"}}]})


def test_deleting_text_in_a_doc_or_on_a_slide_is_an_ordinary_edit() -> None:
    assert not destroys(DOC, {"requests": [{"deleteContentRange": {"range": {}}}]})
    assert not destroys(SLIDES, {"requests": [{"deleteText": {"objectId": "box_1"}}]})
