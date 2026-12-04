"""On-demand Linear issue reads through the connection's fresh-token boundary."""

from typing import Any, cast

from atlas.connections.clients import Clients, Line
from atlas.integrations import linear
from atlas.integrations.errors import ProviderError
from atlas.integrations.limits import Limit

PROJECT_FIELDS = (
    "id name description content url startDate targetDate lead { id name } "
    "teams(first: 50) { nodes { id name } pageInfo { hasNextPage endCursor "
    "} }"
)

ISSUE_FIELDS = (
    "id identifier title description url updatedAt state { id name } team "
    "{ id name key } assignee { id name } project { id name } labels { "
    "nodes { id name } }"
)


class Linear:
    async def issue(self, line: Line, identifier: str) -> dict[str, Any]:
        query = "query AtlasIssue($id: String!) { issue(id: $id) { " + ISSUE_FIELDS + " } }"
        result = await line.call(
            lambda token: _request(line, token, query, {"id": linear.issue_id(identifier)})
        )
        raw: object = result.get("issue")
        if not isinstance(raw, dict) or not cast(dict[str, Any], raw).get("id"):
            raise ProviderError("not_found", "Linear returned no accessible issue.")
        return result

    async def find(
        self,
        line: Line,
        kind: str,
        query_text: str,
        filters: dict[str, str],
        limit: int,
        cursor: str | None,
    ) -> dict[str, Any]:
        catalog = {
            "issues": ("IssueFilter", ISSUE_FIELDS, "title"),
            "projects": (
                "ProjectFilter",
                "id name description url startDate targetDate lead { id name }",
                "name",
            ),
            "teams": ("TeamFilter", "id name key", "name"),
            "members": ("UserFilter", "id name email", "name"),
            "states": ("WorkflowStateFilter", "id name type team { id name }", "name"),
            "labels": ("IssueLabelFilter", "id name team { id name }", "name"),
        }
        if kind not in catalog:
            raise ProviderError(
                "failed", "Choose issues, projects, teams, members, states or labels."
            )
        filter_type, fields, word_field = catalog[kind]
        root = {"members": "users", "states": "workflowStates", "labels": "issueLabels"}.get(
            kind, kind
        )
        where: dict[str, Any] = {}
        if query_text:
            where[word_field] = {"containsIgnoreCase": query_text}
        allowed = {
            "issues": {
                "team": "team",
                "project": "project",
                "state": "state",
                "owner": "assignee",
                "label": "labels",
            },
            "projects": {"team": "teams", "owner": "lead"},
            "states": {"team": "team"},
            "labels": {"team": "team"},
        }.get(kind, {})
        for field, value in filters.items():
            if field not in allowed:
                raise ProviderError("failed", f"{field} isn't a supported filter for {kind}.")
            match = {"id": {"eq": uuid_id(value)}}
            where[allowed[field]] = (
                {"some": match}
                if field == "label" or (kind == "projects" and field == "team")
                else match
            )
        query = (
            f"query AtlasList($first: Int!, $after: String, $filter: {filter_type}) {{ "
            f"{root}(first: $first, after: $after, filter: $filter) {{ nodes {{ {fields} }} "
            "pageInfo { hasNextPage endCursor } } }"
        )
        result = await line.call(
            lambda token: _request(
                line, token, query, {"first": limit, "after": cursor, "filter": where}
            )
        )
        raw: object = result.get(root)
        if not isinstance(raw, dict):
            raise ProviderError("failed", "Linear returned incomplete search data.")
        page = cast(dict[str, Any], raw)
        return {
            "items": page.get("nodes", []),
            "more": bool(page.get("pageInfo", {}).get("hasNextPage")),
            "next_cursor": page.get("pageInfo", {}).get("endCursor"),
            "note": "Title/name search only. Follow the cursor for remaining candidates.",
        }

    async def context(
        self, line: Line, kind: str, identifier: str, limit: int, cursor: str | None
    ) -> dict[str, Any]:
        if kind == "project":
            query = (
                "query AtlasProject($id: String!) { project(id: $id) { id name "
                "description content url startDate targetDate lead { id name } "
                "teams(first: 50) { nodes { id name } pageInfo { hasNextPage endCursor "
                "} } } }"
            )
            variables: dict[str, Any] = {"id": uuid_id(identifier)}
        elif kind == "comments":
            query = (
                "query AtlasComments($id: String!, $first: Int!, $after: String) { "
                "issue(id: $id) { id url comments(first: $first, after: $after) { "
                "nodes { id body url user { id name } createdAt } pageInfo { "
                "hasNextPage endCursor } } } }"
            )
            variables = {"id": linear.issue_id(identifier), "first": limit, "after": cursor}
        else:
            raise ProviderError("failed", "Choose project or comments context.")
        return await line.call(lambda token: _request(line, token, query, variables))

    async def reference(self, line: Line, kind: str, identifier: str) -> dict[str, Any]:
        fields = {
            "issue": ISSUE_FIELDS + " dueDate",
            "project": PROJECT_FIELDS,
            "comment": "id body url issue { id }",
            "team": "id name key",
            "user": "id name",
            "workflowState": "id name team { id }",
            "issueLabel": "id name team { id }",
        }
        if kind not in fields:
            raise ProviderError("failed", "Unsupported Linear reference.")
        query = f"query AtlasReference($id: String!) {{ {kind}(id: $id) {{ {fields[kind]} }} }}"
        result = await line.call(
            lambda token: _request(line, token, query, {"id": uuid_id(identifier)})
        )
        raw: object = result.get(kind)
        if not isinstance(raw, dict):
            raise ProviderError("not_found", "Linear returned no reference.")
        value = cast(dict[str, Any], raw)
        if value.get("id") != identifier:
            raise ProviderError("not_found", "Linear didn't return that accessible reference.")
        return value

    async def validate(
        self, line: Line, operation: str, identifier: str, fields: dict[str, Any]
    ) -> None:
        allowed = {
            "issueCreate": {
                "title",
                "description",
                "teamId",
                "projectId",
                "stateId",
                "assigneeId",
                "labelIds",
                "dueDate",
            },
            "issueUpdate": {
                "title",
                "description",
                "projectId",
                "stateId",
                "assigneeId",
                "labelIds",
                "dueDate",
            },
            "commentCreate": {"issueId", "body"},
            "projectCreate": {
                "name",
                "description",
                "content",
                "teamIds",
                "leadId",
                "startDate",
                "targetDate",
            },
            "projectUpdate": {
                "name",
                "description",
                "content",
                "leadId",
                "startDate",
                "targetDate",
            },
        }
        if operation not in allowed or not fields or fields.keys() - allowed[operation]:
            raise ProviderError("failed", "Give only supported Linear fields for this operation.")
        if operation == "issueCreate" and (not fields.get("title") or not fields.get("teamId")):
            raise ProviderError("failed", "Issue creation needs title and exact teamId.")
        if operation == "projectCreate" and (not fields.get("name") or not fields.get("teamIds")):
            raise ProviderError("failed", "Project creation needs name and exact teamIds.")
        if operation == "commentCreate" and (not fields.get("body") or not fields.get("issueId")):
            raise ProviderError("failed", "Comments need body and exact issueId.")
        team_id = fields.get("teamId")
        if operation.endswith("Update"):
            existing = await self.reference(
                line, "issue" if operation.startswith("issue") else "project", identifier
            )
            team_id = _team_id(existing)
            if operation.startswith("issue") and not team_id:
                raise ProviderError("failed", "Linear returned incomplete issue team data.")
        for field, value in fields.items():
            if value is None and field in (
                "assigneeId",
                "projectId",
                "leadId",
                "dueDate",
                "startDate",
                "targetDate",
            ):
                continue
            if field in ("teamIds", "labelIds"):
                if (
                    not isinstance(value, list)
                    or len(cast(list[object], value)) > 50
                    or any(not isinstance(item, str) for item in cast(list[object], value))
                ):
                    raise ProviderError("failed", f"{field} must be at most 50 exact UUIDs.")
                for item in cast(list[str], value):
                    await self._validate_reference(
                        line, "team" if field == "teamIds" else "issueLabel", item, team_id
                    )
            elif field.endswith("Id"):
                kinds = {
                    "teamId": "team",
                    "projectId": "project",
                    "stateId": "workflowState",
                    "assigneeId": "user",
                    "leadId": "user",
                    "issueId": "issue",
                }
                if not isinstance(value, str):
                    raise ProviderError("failed", f"{field} needs an exact UUID.")
                await self._validate_reference(line, kinds[field], value, team_id)
            elif field in ("dueDate", "startDate", "targetDate"):
                _check_date(value)
            elif not isinstance(value, str) or len(value) > 30000:
                raise ProviderError("failed", f"{field} must be text up to 30,000 characters.")

    async def _validate_reference(
        self, line: Line, kind: str, identifier: str, team: str | None
    ) -> None:
        value = await self.reference(line, kind, identifier)
        if team and kind == "project":
            teams = value.get("teams", {})
            if teams.get("pageInfo", {}).get("hasNextPage") or not any(
                item.get("id") == team for item in teams.get("nodes", [])
            ):
                raise ProviderError("not_allowed", "Verify a project belonging to this issue team.")
        actual_team = _team_id(value)
        if team and kind in ("workflowState", "issueLabel") and actual_team and actual_team != team:
            raise ProviderError("not_allowed", "That state or label belongs to a different team.")

    async def change(
        self, line: Line, operation: str, identifier: str, fields: dict[str, Any]
    ) -> dict[str, Any]:
        resource = (
            "comment"
            if operation == "commentCreate"
            else ("issue" if operation.startswith("issue") else "project")
        )
        resource_fields = (
            "id body url"
            if resource == "comment"
            else (ISSUE_FIELDS + " dueDate" if resource == "issue" else PROJECT_FIELDS)
        )
        type_name = operation[0].upper() + operation[1:] + "Input"
        declarations = f"$input: {type_name}!" + (
            ", $id: String!" if operation.endswith("Update") else ""
        )
        arguments = "input: $input" + (", id: $id" if operation.endswith("Update") else "")
        variables: dict[str, Any] = {"input": fields}
        if operation.endswith("Update"):
            variables["id"] = identifier
        else:
            variables["input"] = {**fields, "id": identifier}
        query = (
            f"mutation AtlasChange({declarations}) {{ {operation}({arguments}) {{ "
            f"success {resource} {{ {resource_fields} }} " + "} }"
        )
        answer = await line.call(
            lambda token: _request(line, token, query, variables, writing=True)
        )
        outcome = answer.get(operation, {})
        if outcome.get("success") is not True or outcome.get(resource, {}).get("id") != identifier:
            raise ProviderError(
                "failed",
                "Couldn't confirm the change. Check Linear before retrying.",
                uncertain=True,
            )
        return {resource: outcome[resource], "message": "The requested change was made in Linear."}


def uuid_id(value: str) -> str:
    from uuid import UUID

    try:
        return str(UUID(value))
    except ValueError as error:
        raise ProviderError(
            "failed", "Resolve the exact Linear UUID with SearchLinear first."
        ) from error


CLIENTS = Clients(products={"linear": "Linear"}, linear=Linear())


async def _request(
    line: Line, token: str, query: str, variables: dict[str, Any], *, writing: bool = False
) -> dict[str, Any]:
    await line.keep_within((Limit(5000, 3600),), "graphql")
    return await linear.request(line.http, line.presents(token), query, variables, writing=writing)


def _team_id(value: dict[str, Any]) -> str | None:
    raw = value.get("team")
    team = cast(dict[str, Any], raw).get("id") if isinstance(raw, dict) else None
    return team if isinstance(team, str) else None


def _check_date(value: object) -> None:
    from datetime import date

    try:
        if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
            raise ValueError()
    except ValueError as error:
        raise ProviderError("failed", "Dates must be YYYY-MM-DD.") from error
