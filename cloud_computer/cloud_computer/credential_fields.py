"""Shared credential-control identity rules; their scripts never return field values."""

from cloud_computer.page_scripts import method

HOLDS = method("holdsSecret", "credential_fields.js")
