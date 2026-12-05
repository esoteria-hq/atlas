"""The endings of the kinds of file Atlas reads beyond pictures, audio and Office: data, web pages,
code, notebooks, email files and the older and unusual formats below, each with the media type
Atlas keeps a file with it as. One table for the files the user may send
(`store.message_files.KINDS`), the common reader (`integrations.file_text`) and a published
file's preview (`store.published_files`). Imports nothing of Atlas, so the store and the
integrations both read it."""

from collections.abc import Mapping

DATA: Mapping[str, str] = {
    ".json": "application/json",
    ".yaml": "application/yaml",
    ".yml": "application/yaml",
    ".xml": "application/xml",
}
WEB_PAGES: Mapping[str, str] = {".html": "text/html", ".htm": "text/html"}
# Code is kept and read as plain text: no one media type names each language.
CODE = (
    *(".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rb", ".rs", ".c", ".h", ".cpp"),
    *(".cs", ".php", ".swift", ".kt", ".sql", ".sh", ".css", ".toml", ".ini"),
)
NOTEBOOKS: Mapping[str, str] = {".ipynb": "application/x-ipynb+json"}
EMAIL_FILES: Mapping[str, str] = {".eml": "message/rfc822", ".msg": "application/vnd.ms-outlook"}
# The formats people still send, read since issue 06 of files-and-documents: old Office files and
# Apple's iWork files (converted by LibreOffice, or an iWork file's own preview), RTF and
# OpenDocument, zip archives, calendar invites and contact cards.
OLD_OFFICE: Mapping[str, str] = {
    ".doc": "application/msword",
    ".ppt": "application/vnd.ms-powerpoint",
}
DOCUMENTS: Mapping[str, str] = {
    ".rtf": "application/rtf",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".pages": "application/vnd.apple.pages",
}
SPREADSHEETS: Mapping[str, str] = {
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".numbers": "application/vnd.apple.numbers",
}
PRESENTATIONS: Mapping[str, str] = {
    ".odp": "application/vnd.oasis.opendocument.presentation",
    ".key": "application/vnd.apple.keynote",
}
ARCHIVES: Mapping[str, str] = {".zip": "application/zip"}
CALENDARS: Mapping[str, str] = {".ics": "text/calendar"}
CONTACTS: Mapping[str, str] = {".vcf": "text/vcard"}
