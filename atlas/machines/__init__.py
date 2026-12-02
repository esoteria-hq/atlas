"""The machine broker (`atlas machines`, a root service on the server): creates, deletes and wakes
each profile's cloud computer, for that profile only, and holds the AWS permissions.

docs/adr/2026-10-10-each-rep-has-a-cloud-computer-that-holds-no-tokens.md;
docs/adr/2026-10-10-a-cloud-computer-takes-its-release-from-the-server.md.
"""
