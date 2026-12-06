"""Files as Atlas handles them from any provider: one found or opened, as listed."""

from dataclasses import dataclass


@dataclass(frozen=True)
class FileItem:
    # Drive's id, or OneDrive's "<drive id>/<item id>".
    file_id: str
    name: str
    mime_type: str
    modified: str
    owner: str
    link: str
    # Its size in bytes, when the provider says (Drive doesn't for Docs, Sheets and Slides).
    size: int | None = None
    # What changes whenever anyone changes it, so a write never goes over another's: Drive's
    # modifiedTime, OneDrive's cTag (its content's tag); "" when the provider didn't say.
    version: str = ""
    # Who changed it last, as the provider names them ("Dana Reyes <dana@northwind.io>", Drive's
    # lastModifyingUser); "" when it didn't say.
    modified_by: str = ""
    # A number the provider raises with every change to the file on its servers, even one nobody
    # sees in it (Drive's `version`); "" when it didn't say.
    server_version: str = ""
    # Drive doesn't show it to Atlas (it holds `drive.file`), so it was found, and is read,
    # through Docs, Sheets or Slides themselves (`google_documents`).
    drive_hides: bool = False

    @property
    def native(self) -> bool:
        """A Docs, Sheets or Slides file, which exists only as Google's own format."""
        return self.mime_type.startswith("application/vnd.google-apps.")
