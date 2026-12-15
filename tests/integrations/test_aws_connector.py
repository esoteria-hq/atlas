"""Tests for the read-only AWS Dev/Ops connector, using botocore's Stubber with zero network."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, cast

import boto3  # pyright: ignore[reportMissingTypeStubs] - boto3 ships no type stubs
import httpx
import pytest
from botocore.stub import (  # pyright: ignore[reportMissingTypeStubs] - botocore ships no type stubs
    Stubber,
)
from jsonschema import Draft202012Validator

from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.integrations import api_apps, aws_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused

pytestmark = pytest.mark.anyio

ACCESS_KEY = "AKIAIOSFODNN7EXAMPLE"
SECRET_KEY = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
SESSION_TOKEN = "FwoGZXIvYXdzEBYaDExampleSessionToken"
BASE_SETTINGS = {"access_key_id": ACCESS_KEY, "region": "us-west-2"}


class _StubbedSession:
    def __init__(self, clients: dict[str, Any], captured: dict[str, Any]) -> None:
        self._clients, self._captured = clients, captured

    def client(self, service_name: str, **kwargs: Any) -> Any:
        self._captured.setdefault("clients", []).append((service_name, kwargs))
        return self._clients[service_name]


def _make_client(service: str, region: str = "us-west-2") -> Any:
    return cast(
        Any,
        boto3.client(  # pyright: ignore[reportUnknownMemberType] - boto3 ships no type stubs
            service,
            region_name=region,
            aws_access_key_id=ACCESS_KEY,
            aws_secret_access_key=SECRET_KEY,
        ),
    )


def _factory(clients: dict[str, Any], captured: dict[str, Any] | None = None) -> Callable[..., Any]:
    record = captured if captured is not None else {}

    def build(**kwargs: Any) -> _StubbedSession:
        record["session_kwargs"] = kwargs
        return _StubbedSession(clients, record)

    return build


def _http() -> httpx.AsyncClient:
    def unexpected(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"unexpected HTTP {request.url}")

    return httpx.AsyncClient(transport=httpx.MockTransport(unexpected))


async def _send_stubbed(
    service: str,
    action: str,
    arguments: dict[str, Any],
    responses: list[tuple[str, dict[str, Any], dict[str, Any]]],
    *,
    settings: dict[str, str] | None = None,
    secrets: dict[str, str] | None = None,
    client_region: str = "us-west-2",
    captured: dict[str, Any] | None = None,
) -> httpx.Response:
    client = _make_client(service, region=client_region)
    stub: Any = Stubber(client)
    with stub:
        for op_name, reply, expected_params in responses:
            stub.add_response(op_name, reply, expected_params)
        async with _http() as http:
            response = await aws_api.send(
                http,
                SECRET_KEY,
                action,
                arguments,
                settings if settings is not None else BASE_SETTINGS,
                secrets=secrets,
                session_factory=_factory({service: client}, captured),
            )
        stub.assert_no_pending_responses()
    return response


def test_aws_app_and_catalogue_match_strict_readonly_contract() -> None:
    app = aws_api.AWS_APP
    assert (app.id, app.name, app.shelf, app.connects_by) == ("aws", "AWS", "code", "key")
    assert app.may_change is None and app.only_listed is True and app.key_help is not None
    assert app.key_check == KeyCheck("get_caller_identity", account=("account",))

    assert isinstance(app.route, ApiRoute)
    assert app.route.base == "https://sts.amazonaws.com"
    assert app.route.hosts == ("sts.amazonaws.com",)
    assert app.route.response_bytes == 2 * 1024 * 1024
    assert set(app.route.withheld) >= {
        "SecretAccessKey",
        "SessionToken",
        "aws_secret_access_key",
        "aws_session_token",
    }
    expected_regions = (
        "us-east-1",
        "us-east-2",
        "us-west-1",
        "us-west-2",
        "eu-west-1",
        "eu-west-2",
        "eu-central-1",
        "ap-southeast-1",
        "ap-southeast-2",
        "ap-northeast-1",
    )
    assert tuple(code for code, _ in aws_api.AWS_REGIONS) == expected_regions

    by_id = {setting.id: setting for setting in app.settings}
    assert set(by_id) == {"access_key_id", "region", "session_token"}
    assert by_id["access_key_id"].identity is True and by_id["access_key_id"].secret is False
    assert by_id["region"].kind == "choice" and by_id["region"].default == "us-east-1"
    assert by_id["region"].choices == aws_api.AWS_REGIONS
    assert by_id["session_token"].secret is True and by_id["session_token"].default == ""

    methods = api_apps.methods(app)
    expected = {
        "get_caller_identity",
        "list_s3_buckets",
        "describe_ec2_instances",
        "list_ecs_clusters",
        "list_lambda_functions",
        "describe_rds_instances",
        "describe_log_groups",
        "filter_log_events",
        "get_metric_statistics",
        "get_cost_and_usage",
    }
    assert set(methods) == expected and set(app.free) == expected and app.changes == ()
    for method in methods.values():
        assert method.http_method == "POST" and method.reads is True and method.parameters == {}
        assert method.input_schema is not None
        assert method.input_schema.get("additionalProperties") is False
        cast(Any, Draft202012Validator).check_schema(method.input_schema)


async def test_get_caller_identity_and_session_token_from_secrets() -> None:
    captured: dict[str, Any] = {}
    reply = {
        "UserId": "AIDACKCEVSQ6C2EXAMPLE",
        "Account": "123456789012",
        "Arn": "arn:aws:iam::123456789012:user/readonly",
    }
    response = await _send_stubbed(
        "sts",
        "get_caller_identity",
        {},
        [("get_caller_identity", reply, {})],
        secrets={"session_token": SESSION_TOKEN},
        captured=captured,
    )
    assert response.status_code == 200
    assert response.json() == {
        "account": "123456789012",
        "user_id": "AIDACKCEVSQ6C2EXAMPLE",
        "arn": "arn:aws:iam::123456789012:user/readonly",
        "region": "us-west-2",
    }
    assert captured["session_kwargs"] == {
        "aws_access_key_id": ACCESS_KEY,
        "aws_secret_access_key": SECRET_KEY,
        "aws_session_token": SESSION_TOKEN,
        "region_name": "us-west-2",
    }


async def test_list_s3_buckets_serializes_creation_dates_to_utc_iso() -> None:
    created = datetime(2025, 3, 10, 14, 30, 0, tzinfo=timezone(timedelta(hours=2)))
    reply = {
        "Owner": {"ID": "owner-1", "DisplayName": "ops"},
        "Buckets": [{"Name": "prod-logs-bucket", "CreationDate": created}],
    }
    response = await _send_stubbed("s3", "list_s3_buckets", {}, [("list_buckets", reply, {})])
    assert response.status_code == 200
    assert response.json() == {
        "owner": {"id": "owner-1", "display_name": "ops"},
        "buckets": [{"name": "prod-logs-bucket", "creation_date": "2025-03-10T12:30:00Z"}],
        "count": 1,
    }


async def test_describe_ec2_instances_filters_and_flattens_tags() -> None:
    inst = {
        "InstanceId": "i-0123456789abcdef0",
        "State": {"Name": "running"},
        "InstanceType": "m6i.large",
        "PrivateIpAddress": "10.0.1.25",
        "PublicIpAddress": "203.0.113.10",
        "LaunchTime": datetime(2026, 2, 1, 8, 15, 0, tzinfo=UTC),
        "Placement": {"AvailabilityZone": "us-west-2a"},
        "Tags": [{"Key": "Name", "Value": "api-node-1"}, {"Key": "env", "Value": "prod"}],
    }
    expected_params = {
        "Filters": [{"Name": "instance-state-name", "Values": ["running"]}],
        "MaxResults": 25,
    }
    response = await _send_stubbed(
        "ec2",
        "describe_ec2_instances",
        {"state": "running", "max_results": 25},
        [("describe_instances", {"Reservations": [{"Instances": [inst]}]}, expected_params)],
    )
    assert response.status_code == 200
    assert response.json() == {
        "region": "us-west-2",
        "instances": [
            {
                "instance_id": "i-0123456789abcdef0",
                "state": "running",
                "instance_type": "m6i.large",
                "private_ip": "10.0.1.25",
                "public_ip": "203.0.113.10",
                "launch_time": "2026-02-01T08:15:00Z",
                "availability_zone": "us-west-2a",
                "tags": {"Name": "api-node-1", "env": "prod"},
            }
        ],
        "count": 1,
    }


async def test_describe_ec2_instances_with_instance_ids_omits_max_results_from_aws_call() -> None:
    rows = [
        {"InstanceId": "i-0001", "State": {"Name": "running"}},
        {"InstanceId": "i-0002", "State": {"Name": "stopped"}},
    ]
    response = await _send_stubbed(
        "ec2",
        "describe_ec2_instances",
        {"instance_ids": ["i-0001", "i-0002"], "max_results": 1},
        [
            (
                "describe_instances",
                {"Reservations": [{"Instances": rows}]},
                {"InstanceIds": ["i-0001", "i-0002"]},
            )
        ],
    )
    body = response.json()
    assert response.status_code == 200 and body["count"] == 1
    assert [row["instance_id"] for row in body["instances"]] == ["i-0001"]


async def test_list_ecs_clusters_returns_arns_and_status_summary() -> None:
    arn = "arn:aws:ecs:us-west-2:123456789012:cluster/prod-core"
    cluster = {
        "clusterArn": arn,
        "clusterName": "prod-core",
        "status": "ACTIVE",
        "runningTasksCount": 14,
        "pendingTasksCount": 1,
        "activeServicesCount": 4,
        "registeredContainerInstancesCount": 3,
    }
    response = await _send_stubbed(
        "ecs",
        "list_ecs_clusters",
        {"max_results": 10},
        [
            ("list_clusters", {"clusterArns": [arn]}, {"maxResults": 10}),
            ("describe_clusters", {"clusters": [cluster]}, {"clusters": [arn]}),
        ],
    )
    assert response.status_code == 200
    body = response.json()
    assert body["cluster_arns"] == [arn] and body["count"] == 1
    assert body["clusters"][0] == {
        "cluster_arn": arn,
        "cluster_name": "prod-core",
        "status": "ACTIVE",
        "running_tasks_count": 14,
        "pending_tasks_count": 1,
        "active_services_count": 4,
        "registered_container_instances_count": 3,
    }


async def test_list_ecs_clusters_empty_skips_describe_clusters() -> None:
    response = await _send_stubbed(
        "ecs", "list_ecs_clusters", {}, [("list_clusters", {"clusterArns": []}, {})]
    )
    assert response.status_code == 200
    assert response.json() == {
        "region": "us-west-2",
        "cluster_arns": [],
        "clusters": [],
        "count": 0,
    }


async def test_list_lambda_functions() -> None:
    fn_arn = "arn:aws:lambda:us-west-2:123456789012:function:billing-sync"
    fn = {
        "FunctionName": "billing-sync",
        "FunctionArn": fn_arn,
        "Runtime": "python3.12",
        "MemorySize": 512,
        "Timeout": 30,
        "LastModified": "2026-03-01T10:00:00.000+0000",
        "CodeSize": 40960,
        "Description": "Daily billing rollup",
    }
    response = await _send_stubbed(
        "lambda",
        "list_lambda_functions",
        {"max_items": 20},
        [("list_functions", {"Functions": [fn]}, {"MaxItems": 20})],
    )
    assert response.status_code == 200
    assert response.json()["functions"] == [
        {
            "function_name": "billing-sync",
            "function_arn": fn_arn,
            "runtime": "python3.12",
            "memory_size": 512,
            "timeout": 30,
            "last_modified": "2026-03-01T10:00:00.000+0000",
            "code_size": 40960,
            "description": "Daily billing rollup",
        }
    ]


async def test_describe_rds_instances() -> None:
    db = {
        "DBInstanceIdentifier": "prod-pg-1",
        "Engine": "postgres",
        "EngineVersion": "16.3",
        "DBInstanceStatus": "available",
        "DBInstanceClass": "db.r6g.large",
        "Endpoint": {"Address": "prod-pg-1.abc123.us-west-2.rds.amazonaws.com", "Port": 5432},
        "MultiAZ": True,
        "AvailabilityZone": "us-west-2a",
        "InstanceCreateTime": datetime(2025, 11, 20, 6, 0, 0, tzinfo=UTC),
    }
    response = await _send_stubbed(
        "rds",
        "describe_rds_instances",
        {"db_instance_identifier": "prod-pg-1"},
        [("describe_db_instances", {"DBInstances": [db]}, {"DBInstanceIdentifier": "prod-pg-1"})],
    )
    assert response.status_code == 200
    assert response.json()["db_instances"] == [
        {
            "db_instance_identifier": "prod-pg-1",
            "engine": "postgres",
            "engine_version": "16.3",
            "status": "available",
            "db_instance_class": "db.r6g.large",
            "endpoint": {"address": "prod-pg-1.abc123.us-west-2.rds.amazonaws.com", "port": 5432},
            "multi_az": True,
            "availability_zone": "us-west-2a",
            "instance_create_time": "2025-11-20T06:00:00Z",
        }
    ]


async def test_describe_log_groups() -> None:
    group_arn = "arn:aws:logs:us-west-2:123456789012:log-group:/aws/lambda/billing-sync:*"
    group = {
        "logGroupName": "/aws/lambda/billing-sync",
        "arn": group_arn,
        "creationTime": 1740000000000,
        "retentionInDays": 30,
        "storedBytes": 1048576,
    }
    response = await _send_stubbed(
        "logs",
        "describe_log_groups",
        {"prefix": "/aws/lambda/", "limit": 20},
        [
            (
                "describe_log_groups",
                {"logGroups": [group]},
                {"logGroupNamePrefix": "/aws/lambda/", "limit": 20},
            )
        ],
    )
    assert response.status_code == 200
    assert response.json()["log_groups"] == [
        {
            "log_group_name": "/aws/lambda/billing-sync",
            "arn": group_arn,
            "creation_time": 1740000000000,
            "retention_in_days": 30,
            "stored_bytes": 1048576,
        }
    ]


async def test_filter_log_events() -> None:
    event = {
        "eventId": "evt-1",
        "logStreamName": "2026/03/01/[$LATEST]abc",
        "timestamp": 1772352000000,
        "ingestionTime": 1772352001000,
        "message": "ERROR timeout talking to upstream",
    }
    expected_params = {
        "logGroupName": "/aws/lambda/billing-sync",
        "filterPattern": "ERROR",
        "startTime": 1772350000000,
        "endTime": 1772355000000,
        "limit": 50,
    }
    response = await _send_stubbed(
        "logs",
        "filter_log_events",
        {
            "log_group_name": "/aws/lambda/billing-sync",
            "filter_pattern": "ERROR",
            "start_time_ms": 1772350000000,
            "end_time_ms": 1772355000000,
            "limit": 50,
        },
        [("filter_log_events", {"events": [event]}, expected_params)],
    )
    assert response.status_code == 200
    assert response.json()["events"] == [
        {
            "event_id": "evt-1",
            "log_stream_name": "2026/03/01/[$LATEST]abc",
            "timestamp": 1772352000000,
            "ingestion_time": 1772352001000,
            "message": "ERROR timeout talking to upstream",
        }
    ]


async def test_get_metric_statistics_parses_timestamps_and_dimensions() -> None:
    start, end = datetime(2026, 3, 1, 0, 0, tzinfo=UTC), datetime(2026, 3, 1, 1, 0, tzinfo=UTC)
    t1, t2 = datetime(2026, 3, 1, 0, 5, tzinfo=UTC), datetime(2026, 3, 1, 0, 10, tzinfo=UTC)
    reply = {
        "Label": "CPUUtilization",
        "Datapoints": [
            {"Timestamp": t2, "Average": 41.2, "Maximum": 72.0, "Unit": "Percent"},
            {"Timestamp": t1, "Average": 22.5, "Maximum": 35.0, "Unit": "Percent"},
        ],
    }
    expected_params = {
        "Namespace": "AWS/EC2",
        "MetricName": "CPUUtilization",
        "Dimensions": [{"Name": "InstanceId", "Value": "i-0123456789abcdef0"}],
        "StartTime": start,
        "EndTime": end,
        "Period": 300,
        "Statistics": ["Average", "Maximum"],
    }
    response = await _send_stubbed(
        "cloudwatch",
        "get_metric_statistics",
        {
            "namespace": "AWS/EC2",
            "metric_name": "CPUUtilization",
            "start_time": "2026-03-01T00:00:00Z",
            "end_time": "2026-03-01T01:00:00Z",
            "period": 300,
            "statistics": ["Average", "Maximum"],
            "dimensions": [{"name": "InstanceId", "value": "i-0123456789abcdef0"}],
        },
        [("get_metric_statistics", reply, expected_params)],
    )
    assert response.status_code == 200
    assert response.json()["datapoints"] == [
        {"Timestamp": "2026-03-01T00:05:00Z", "Average": 22.5, "Maximum": 35.0, "Unit": "Percent"},
        {"Timestamp": "2026-03-01T00:10:00Z", "Average": 41.2, "Maximum": 72.0, "Unit": "Percent"},
    ]


async def test_get_cost_and_usage_targets_us_east_1_and_groups_by_service() -> None:
    captured: dict[str, Any] = {}
    row = {
        "TimePeriod": {"Start": "2026-02-01", "End": "2026-03-01"},
        "Estimated": False,
        "Groups": [
            {
                "Keys": ["Amazon Elastic Compute Cloud - Compute"],
                "Metrics": {"UnblendedCost": {"Amount": "1420.50", "Unit": "USD"}},
            }
        ],
    }
    expected_params = {
        "TimePeriod": {"Start": "2026-02-01", "End": "2026-03-01"},
        "Granularity": "MONTHLY",
        "Metrics": ["UnblendedCost"],
        "GroupBy": [{"Type": "DIMENSION", "Key": "SERVICE"}],
    }
    response = await _send_stubbed(
        "ce",
        "get_cost_and_usage",
        {
            "start_date": "2026-02-01",
            "end_date": "2026-03-01",
            "granularity": "MONTHLY",
            "group_by": "SERVICE",
        },
        [("get_cost_and_usage", {"ResultsByTime": [row]}, expected_params)],
        settings={"access_key_id": ACCESS_KEY, "region": "eu-west-1"},
        client_region="us-east-1",
        captured=captured,
    )
    assert response.status_code == 200
    assert captured["clients"][0][0] == "ce"
    assert captured["clients"][0][1]["region_name"] == "us-east-1"
    body = response.json()
    assert body["granularity"] == "MONTHLY" and body["group_by"] == "SERVICE" and body["count"] == 1


async def test_check_key_returns_account_and_refuses_invalid_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sts_ok = _make_client("sts")
    stub_ok: Any = Stubber(sts_ok)
    monkeypatch.setattr(aws_api, "_default_session_factory", _factory({"sts": sts_ok}))
    with stub_ok:
        stub_ok.add_response(
            "get_caller_identity",
            {
                "UserId": "AIDACKCEVSQ6C2EXAMPLE",
                "Account": "123456789012",
                "Arn": "arn:aws:iam::123456789012:user/readonly",
            },
            {},
        )
        async with _http() as http:
            account = await aws_api.check_key(
                aws_api.AWS_APP, http, SECRET_KEY, BASE_SETTINGS, {"session_token": ""}
            )
        stub_ok.assert_no_pending_responses()

    assert account == KeyAccount(
        key="123456789012:us-west-2",
        name="AWS 123456789012 (us-west-2)",
        address="arn:aws:iam::123456789012:user/readonly",
    )

    sts_bad = _make_client("sts")
    stub_bad: Any = Stubber(sts_bad)
    monkeypatch.setattr(aws_api, "_default_session_factory", _factory({"sts": sts_bad}))
    with stub_bad:
        stub_bad.add_client_error(
            "get_caller_identity",
            service_error_code="InvalidClientTokenId",
            service_message="The security token included in the request is invalid.",
            http_status_code=403,
        )
        async with _http() as http:
            with pytest.raises(KeyRefused, match="invalid"):
                await aws_api.check_key(aws_api.AWS_APP, http, SECRET_KEY, BASE_SETTINGS, {})
        stub_bad.assert_no_pending_responses()


@pytest.mark.parametrize(
    ("code", "aws_http_status", "expected_status"),
    [
        ("InvalidClientTokenId", 403, 401),
        ("SignatureDoesNotMatch", 403, 401),
        ("ExpiredToken", 400, 401),
        ("AccessDenied", 403, 403),
        ("AccessDeniedException", 403, 403),
        ("ValidationException", 400, 400),
        ("ResourceNotFoundException", 400, 404),
        ("ThrottlingException", 400, 429),
    ],
)
async def test_client_errors_map_to_uniform_http_status_and_scrub_secrets(
    code: str, aws_http_status: int, expected_status: int
) -> None:
    sts = _make_client("sts")
    stub: Any = Stubber(sts)
    with stub:
        stub.add_client_error(
            "get_caller_identity",
            service_error_code=code,
            service_message=f"refused with {SECRET_KEY} and {SESSION_TOKEN}",
            http_status_code=aws_http_status,
        )
        async with _http() as http:
            response = await aws_api.send(
                http,
                SECRET_KEY,
                "get_caller_identity",
                {},
                BASE_SETTINGS,
                secrets={"session_token": SESSION_TOKEN},
                session_factory=_factory({"sts": sts}),
            )
        stub.assert_no_pending_responses()

    assert response.status_code == expected_status
    assert response.json()["error"]["code"] == code
    assert SECRET_KEY not in response.text and SESSION_TOKEN not in response.text


@pytest.mark.parametrize(
    "bad_region",
    ["", "us-gov-west-1", "us-east-1.evil.test", "169.254.169.254", "../us-east-1"],
)
async def test_region_allowlist_rejects_arbitrary_regions(bad_region: str) -> None:
    async with _http() as http:
        with pytest.raises(ProviderError) as exc:
            await aws_api.send(
                http,
                SECRET_KEY,
                "get_caller_identity",
                {},
                {"access_key_id": ACCESS_KEY, "region": bad_region},
                session_factory=_factory({}),
            )
    assert exc.value.kind == "needs_reconnect"


async def test_per_call_region_override_rejects_unlisted_region() -> None:
    async with _http() as http:
        with pytest.raises(ProviderError) as exc:
            await aws_api.send(
                http,
                SECRET_KEY,
                "describe_ec2_instances",
                {"region": "mars-north-1"},
                BASE_SETTINGS,
                session_factory=_factory({}),
            )
    assert exc.value.kind == "failed"


@pytest.mark.parametrize("bad_key", ["", "   ", "AKIA bad space", "AKIA\nINJECT", "AKIA/SLASH"])
async def test_invalid_access_key_id_is_rejected_before_session(bad_key: str) -> None:
    called = False

    def fail_factory(**_kwargs: Any) -> Any:
        nonlocal called
        called = True
        raise AssertionError("session_factory must not run for invalid access_key_id")

    async with _http() as http:
        with pytest.raises(ProviderError) as exc:
            await aws_api.send(
                http,
                SECRET_KEY,
                "get_caller_identity",
                {},
                {"access_key_id": bad_key, "region": "us-east-1"},
                session_factory=fail_factory,
            )
    assert exc.value.kind == "needs_reconnect" and called is False


async def test_unknown_or_mutating_action_is_refused() -> None:
    async with _http() as http:
        with pytest.raises(ProviderError) as exc:
            await aws_api.send(
                http,
                SECRET_KEY,
                "terminate_instances",
                {"instance_ids": ["i-0001"]},
                BASE_SETTINGS,
                session_factory=_factory({}),
            )
    assert exc.value.kind == "not_allowed"


async def test_session_token_is_only_read_from_secrets_never_settings() -> None:
    captured: dict[str, Any] = {}
    reply = {"UserId": "U1", "Account": "123456789012", "Arn": "arn:aws:iam::123456789012:user/a"}
    await _send_stubbed(
        "sts",
        "get_caller_identity",
        {},
        [("get_caller_identity", reply, {})],
        settings={**BASE_SETTINGS, "session_token": "should-be-ignored"},
        secrets={"session_token": ""},
        captured=captured,
    )
    assert captured["session_kwargs"]["aws_session_token"] is None


def test_default_session_uses_explicit_credentials_and_disables_imds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAENVSHOULDNOTBEUSED")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "env-secret-should-not-be-used")
    monkeypatch.setenv("AWS_ENDPOINT_URL", "http://169.254.169.254")
    session = aws_api._default_session_factory(  # pyright: ignore[reportPrivateUsage] - verifies IMDS isolation invariant
        aws_access_key_id=ACCESS_KEY,
        aws_secret_access_key=SECRET_KEY,
        aws_session_token=None,
        region_name="us-east-1",
    )
    creds = session.get_credentials()
    assert creds is not None and creds.method == "explicit"
    assert (creds.access_key, creds.secret_key, creds.token) == (ACCESS_KEY, SECRET_KEY, None)
    assert session._session.get_config_variable("metadata_service_num_attempts") == 0
    assert session._session.get_config_variable("ec2_metadata_v1_disabled") is True
    assert session._session.get_config_variable("ignore_configured_endpoint_urls") is True
    assert session._session.get_config_variable("credentials_file") == ""
    assert session._session.get_config_variable("config_file") == ""
    sts_client = aws_api._client(  # pyright: ignore[reportPrivateUsage] - verifies endpoint isolation
        session, "sts", "us-east-1"
    )
    assert sts_client.meta.endpoint_url == "https://sts.us-east-1.amazonaws.com"


async def test_time_range_validation_rejects_inverted_windows() -> None:
    cases = [
        (
            "filter_log_events",
            {"log_group_name": "/aws/lambda/app", "start_time_ms": 2000, "end_time_ms": 1000},
            "end_time_ms",
        ),
        (
            "get_metric_statistics",
            {
                "namespace": "AWS/EC2",
                "metric_name": "CPUUtilization",
                "start_time": "2026-03-01T02:00:00Z",
                "end_time": "2026-03-01T01:00:00Z",
                "period": 60,
                "statistics": ["Average"],
            },
            "end_time",
        ),
        (
            "get_cost_and_usage",
            {"start_date": "2026-03-01", "end_date": "2026-03-01", "granularity": "DAILY"},
            "end_date",
        ),
    ]
    async with _http() as http:
        for action, arguments, pattern in cases:
            with pytest.raises(ProviderError, match=pattern):
                await aws_api.send(
                    http, SECRET_KEY, action, arguments, BASE_SETTINGS, session_factory=_factory({})
                )


def test_normalize_handles_datetimes_decimals_and_strips_withheld_keys() -> None:
    naive = datetime(2026, 4, 5, 12, 0, 0)
    offset = datetime(2026, 4, 5, 14, 0, 0, tzinfo=timezone(timedelta(hours=2)))
    normalized = aws_api._normalize(  # pyright: ignore[reportPrivateUsage] - direct unit check for recursive serializer
        {
            "naive": naive,
            "offset": offset,
            "amount": Decimal("12.34"),
            "SecretAccessKey": "leaked",
            "nested": {"SessionToken": "leaked-2", "ok": b"hello"},
        }
    )
    assert normalized == {
        "naive": "2026-04-05T12:00:00Z",
        "offset": "2026-04-05T12:00:00Z",
        "amount": 12.34,
        "nested": {"ok": "hello"},
    }


async def test_oversized_log_response_is_bounded_cleanly() -> None:
    big_events = [
        {
            "eventId": f"e-{i}",
            "logStreamName": "stream",
            "timestamp": 1772352000000 + i,
            "ingestionTime": 1772352000000 + i,
            "message": "x" * 20_000,
        }
        for i in range(130)
    ]
    response = await _send_stubbed(
        "logs",
        "filter_log_events",
        {"log_group_name": "/aws/lambda/noisy"},
        [
            (
                "filter_log_events",
                {"events": big_events},
                {"logGroupName": "/aws/lambda/noisy", "limit": 100},
            )
        ],
    )
    assert response.status_code == 200 and len(response.content) <= 2 * 1024 * 1024
    body = response.json()
    assert body["truncated"] is True and 0 < body["count"] == len(body["events"]) < len(big_events)
