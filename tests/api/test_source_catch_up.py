"""As the engine starts it reads each instant source once from where it stopped, so a change made
while it was down still reaches Atlas; nothing repeats on a timer."""

from atlas.api import source_catch_up
from atlas.api.google_observers import position_key
from atlas.integrations import google_event_bindings as google
from atlas.integrations import graph_event_bindings as graph
from atlas.store import connections, source_wakes
from atlas.store.db import connect


def test_starting_wakes_each_google_and_microsoft_source_once() -> None:
    migrated_database = connect()
    mail = connections.save_connection(
        migrated_database, provider="google", address="rep@acme.com", name="", scopes=(), now=1
    )
    outlook = connections.save_connection(
        migrated_database,
        provider="microsoft",
        address="rep@contoso.com",
        name="",
        scopes=(),
        now=1,
    )
    door = "https://atlas.example.com/events/google/" + "f" * 32
    google.save(
        "a" * 32,
        google.Binding(
            mail.id,
            "gmail",
            ("rep@acme.com",),
            1,
            door,
            "projects/p/topics/t",
            "push@p.iam.gserviceaccount.com",
        ),
    )
    google.save(
        "b" * 32,
        google.Binding(
            mail.id,
            "calendar",
            ("rep@acme.com",),
            1,
            "https://atlas.example.com/events/google/" + "b" * 32,
        ),
    )
    callback = "https://atlas.example.com/events/graph/" + "c" * 32
    bound = graph.Binding(outlook.id, "me/messages", "mail", "s" * 40, "sub", 3, callback, 0.0)
    graph.save("c" * 32, bound)

    source_catch_up.wake_all(migrated_database, now=10)

    assert source_wakes.due(migrated_database, mail.id, "mail")
    assert source_wakes.due(migrated_database, mail.id, position_key("b" * 32, "rep@acme.com"))
    assert source_wakes.due(migrated_database, outlook.id, "graph:" + "c" * 32 + ":3")
