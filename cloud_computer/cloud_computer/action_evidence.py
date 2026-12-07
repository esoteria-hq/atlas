"""Bounded action evidence from the live element and form, hashed for dispatch-time checks."""

from cloud_computer.page_scripts import method

SCRIPT = method("actionEvidence", "credential_fields.js", "action_evidence.js")
