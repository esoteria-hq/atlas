-- Exact read-only page/file observation choices, removed with their connection.
CREATE TABLE business_resource_watches (
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('notion.page','figma.file')),
    resource TEXT NOT NULL,
    grants TEXT NOT NULL,
    revision TEXT NOT NULL,
    PRIMARY KEY(connection_id,kind,resource)
);
