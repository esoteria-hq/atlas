"""What the apps' pair (SearchAppActions, RunAppAction) says when it is asked for an app Atlas works
in with tools of its own (Linear, Notion, Slack, LinkedIn): those tools, found in the registry by
the namespace they were registered in or the account they need, never from a list kept here."""

from collections.abc import Collection

from atlas.store.connections import PROVIDER_NAMES
from atlas.tools.registry import Account, namespace_of, needs_of, registered_names

# The namespaces that hold Atlas's own and the apps' pair: no app is called by them.
_NOT_AN_APP = frozenset({"atlas", "apps"})


def _plain(name: str) -> str:
    return "".join(name.casefold().split())


def _names_of_its_app(tool: str) -> set[str]:
    """What an app a tool works in is called: its namespace and the kind and provider of the
    account it needs, each also by the name the user sees (`PROVIDER_NAMES`)."""
    names: set[str] = set()
    namespace = namespace_of(tool)
    if namespace is not None and namespace not in _NOT_AN_APP:
        names.add(namespace)
    needs = needs_of(tool)
    if isinstance(needs, Account):
        names |= {given for given in (needs.kind, needs.provider) if given}
    return {_plain(each) for name in names for each in (name, PROVIDER_NAMES.get(name, name))}


def own_tools(named: str, offered: Collection[str]) -> list[str]:
    """The tools of this run that work in the app `named`, by name; none when Atlas has no tools
    of its own for it."""
    wanted = _plain(named)
    return sorted(
        tool for tool in registered_names() if tool in offered and wanted in _names_of_its_app(tool)
    )


def use_own_tools(named: str, offered: Collection[str]) -> str | None:
    """What to tell the model that asked the apps' pair for `named`, an app Atlas works in with
    its own tools: which of this run's tools to use; None when it has none for it."""
    tools = own_tools(named, offered)
    if not tools:
        return None
    return (
        f"{named} isn't one of the apps: Atlas works in it with its own tools. Use "
        f"{', '.join(tools)}."
    )
