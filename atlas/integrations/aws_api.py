"""Read-only AWS Dev/Ops connector using isolated explicit-credential boto3 sessions.

Every call uses explicit IAM/STS credentials from Atlas's connection settings and sealed secrets,
never environment variables, shared config files, or EC2 instance metadata (169.254.169.254).
Only the ten read-only operations declared in `catalogues/aws.json` are supported.
"""

import asyncio
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, cast

import httpx

from atlas.apps_entry import ApiRoute, App, AppSetting, KeyCheck, KeyHelp
from atlas.integrations.errors import ProviderError, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.text_security import redact

type Json = dict[str, Any]
type _Handler = Callable[[Any, Json, str], Json]

AWS_REGIONS: tuple[tuple[str, str], ...] = (
    ("us-east-1", "US East (N. Virginia) · us-east-1"),
    ("us-east-2", "US East (Ohio) · us-east-2"),
    ("us-west-1", "US West (N. California) · us-west-1"),
    ("us-west-2", "US West (Oregon) · us-west-2"),
    ("eu-west-1", "EU (Ireland) · eu-west-1"),
    ("eu-west-2", "EU (London) · eu-west-2"),
    ("eu-central-1", "EU (Frankfurt) · eu-central-1"),
    ("ap-southeast-1", "Asia Pacific (Singapore) · ap-southeast-1"),
    ("ap-southeast-2", "Asia Pacific (Sydney) · ap-southeast-2"),
    ("ap-northeast-1", "Asia Pacific (Tokyo) · ap-northeast-1"),
)

_ALLOWED_REGIONS: frozenset[str] = frozenset(code for code, _ in AWS_REGIONS)
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_WITHHELD_FIELDS: tuple[str, ...] = (
    "SecretAccessKey",
    "SessionToken",
    "aws_secret_access_key",
    "aws_session_token",
)
_WITHHELD_SET: frozenset[str] = frozenset(_WITHHELD_FIELDS)
_ACCESS_KEY_ID = re.compile(r"^[A-Za-z0-9]{4,128}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_AWS_READ_ACTIONS: tuple[str, ...] = (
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
)

AWS_APP = App(
    id="aws",
    name="AWS",
    what="Read-only AWS cost, CloudWatch, EC2, ECS, Lambda, RDS and S3 inspection",
    shelf="code",
    route=ApiRoute(
        base="https://sts.amazonaws.com",
        hosts=("sts.amazonaws.com",),
        auth="bearer",
        response_bytes=_MAX_RESPONSE_BYTES,
        withheld=_WITHHELD_FIELDS,
    ),
    connects_by="key",
    reads=(
        "your AWS account identity, S3 buckets, EC2, ECS, Lambda, RDS resources,"
        " CloudWatch logs and metrics, and Cost Explorer spend"
    ),
    may_change=None,
    who_signed_in=None,
    key_help=KeyHelp(
        "Create a read-only IAM user or STS credential (ReadOnlyAccess or scoped"
        " Cost/CloudWatch/EC2/Lambda/RDS/S3 read policy) and paste its Secret Access Key here.",
        "https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_access-keys.html",
    ),
    key_check=KeyCheck("get_caller_identity", account=("account",)),
    settings=(
        AppSetting(
            "access_key_id",
            "Access Key ID",
            "Your IAM Access Key ID (for example AKIA... or ASIA...).",
            "text",
            "with_key",
            identity=True,
        ),
        AppSetting(
            "region",
            "Default AWS region",
            "The default AWS region for EC2, ECS, Lambda, RDS, and CloudWatch reads.",
            "choice",
            "with_key",
            default="us-east-1",
            choices=AWS_REGIONS,
        ),
        AppSetting(
            "session_token",
            "Session Token (optional)",
            "Only needed for temporary STS credentials (ASIA...). Leave blank for IAM user keys.",
            "text",
            "with_key",
            default="",
            secret=True,
        ),
    ),
    free=_AWS_READ_ACTIONS,
    only_listed=True,
)

# Map AWS service error codes to uniform HTTP statuses for api_apps.refusal.
_ERROR_STATUS: dict[str, int] = {
    "InvalidClientTokenId": 401,
    "SignatureDoesNotMatch": 401,
    "ExpiredToken": 401,
    "ExpiredTokenException": 401,
    "InvalidAccessKeyId": 401,
    "UnrecognizedClientException": 401,
    "AuthFailure": 401,
    "InvalidSignatureException": 401,
    "IncompleteSignature": 401,
    "MissingAuthenticationToken": 401,
    "InvalidSecurityToken": 401,
    "AccessDenied": 403,
    "AccessDeniedException": 403,
    "UnauthorizedOperation": 403,
    "AuthorizationError": 403,
    "OptInRequired": 403,
    "ResourceNotFoundException": 404,
    "DBInstanceNotFound": 404,
    "NoSuchBucket": 404,
    "ClusterNotFoundException": 404,
    "InvalidInstanceID.NotFound": 404,
    "Throttling": 429,
    "ThrottlingException": 429,
    "RequestLimitExceeded": 429,
    "TooManyRequestsException": 429,
    "LimitExceededException": 429,
    "ValidationException": 400,
    "ValidationError": 400,
    "InvalidParameterValue": 400,
    "InvalidParameterCombination": 400,
    "InvalidParameterException": 400,
    "InvalidInstanceID.Malformed": 400,
    "InvalidInput": 400,
    "DataUnavailableException": 400,
}

_TRUNCATION_KEYS: tuple[str, ...] = (
    "events",
    "instances",
    "functions",
    "log_groups",
    "buckets",
    "datapoints",
    "results_by_time",
    "clusters",
    "db_instances",
)

# Force explicit credentials and disable EC2 IMDS (169.254.169.254), endpoint overrides,
# and local AWS config files.
_ISOLATED_SESSION_VARS: tuple[tuple[str, object], ...] = (
    ("credentials_file", ""),
    ("config_file", ""),
    ("metadata_service_num_attempts", 0),
    ("ec2_metadata_v1_disabled", True),
    ("ignore_configured_endpoint_urls", True),
)


@dataclass(frozen=True)
class _AwsCredentials:
    access_key_id: str
    secret_access_key: str
    region: str
    session_token: str | None


async def send(
    http: httpx.AsyncClient,
    secret_access_key: str,
    action: str,
    arguments: dict[str, Any],
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
    *,
    session_factory: Callable[..., Any] | None = None,
) -> httpx.Response:
    """Run one read-only AWS operation through an isolated boto3 session and return JSON."""
    del http  # AWS SigV4 requests go through isolated boto3 clients rather than generic httpx.
    handler = _HANDLERS.get(action)
    if handler is None:
        raise ProviderError("not_allowed", f"This AWS operation is not supported: {action}.")

    creds = _validated_credentials(secret_access_key, settings, secrets)
    region = _effective_region(creds.region, arguments)
    secret_values = tuple(v for v in (creds.secret_access_key, creds.session_token or "") if v)

    try:
        from botocore.exceptions import (  # pyright: ignore[reportMissingTypeStubs] - botocore ships no type stubs
            BotoCoreError,
            ClientError,
        )
    except ImportError as error:
        raise ProviderError(
            "failed",
            "AWS connector requires boto3 and botocore in this Atlas installation.",
        ) from error

    factory = session_factory or _default_session_factory

    def _run_sync() -> Json:
        session = factory(
            aws_access_key_id=creds.access_key_id,
            aws_secret_access_key=creds.secret_access_key,
            aws_session_token=creds.session_token,
            region_name=region,
        )
        return handler(session, arguments, region)

    try:
        raw_payload = await asyncio.to_thread(_run_sync)
    except ClientError as error:
        return _client_error_response(error, secret_values=secret_values)
    except BotoCoreError as error:
        return _botocore_error_response(error, secret_values=secret_values)

    normalized = cast(Json, _normalize(raw_payload))
    return httpx.Response(200, json=_bounded_payload(normalized, _MAX_RESPONSE_BYTES))


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str],
) -> KeyAccount:
    """Verify AWS credentials with STS GetCallerIdentity before storing the connection."""
    del app
    try:
        response = await send(http, key, "get_caller_identity", {}, settings, secrets)
    except ProviderError as error:
        raise KeyRefused(str(error)) from error

    if response.is_error:
        said = said_in(response).rstrip(".")
        because = f" ({said})" if said else ""
        if response.status_code in (401, 403):
            raise KeyRefused(
                f"AWS didn't accept those credentials{because}. Check your Access Key ID,"
                " Secret Access Key, and optional Session Token, then try again."
            )
        if response.status_code in (429, 503):
            raise KeyRefused(
                f"AWS couldn't be reached right now{because}. Nothing was stored; try again."
            )
        raise KeyRefused(
            f"AWS answered with an error ({response.status_code}){because}."
            " Nothing was stored; try again."
        )

    try:
        data: object = response.json()
    except ValueError as error:
        raise KeyRefused("AWS returned an invalid identity response. Try again.") from error
    if not isinstance(data, dict):
        raise KeyRefused("AWS returned an invalid identity response. Try again.")
    body = cast(Json, data)
    account_id, region, arn = body.get("account"), body.get("region"), body.get("arn")
    if not isinstance(account_id, str) or not account_id or not isinstance(region, str):
        raise KeyRefused("AWS did not return an account ID for those credentials.")
    return KeyAccount(
        key=f"{account_id}:{region}",
        name=f"AWS {account_id} ({region})",
        address=arn if isinstance(arn, str) else "",
    )


def _validated_credentials(
    secret_access_key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None,
) -> _AwsCredentials:
    access_key_id = settings.get("access_key_id", "").strip()
    if not _ACCESS_KEY_ID.fullmatch(access_key_id):
        raise ProviderError("needs_reconnect", "Connect AWS again with a valid IAM Access Key ID.")
    secret_clean = secret_access_key.strip()
    if not secret_clean or _CONTROL_CHARS.search(secret_clean):
        raise ProviderError(
            "needs_reconnect", "Connect AWS again with a valid IAM Secret Access Key."
        )
    region = settings.get("region", "").strip()
    if region not in _ALLOWED_REGIONS:
        raise ProviderError(
            "needs_reconnect", "Connect AWS again to choose a supported AWS region."
        )
    raw_token = (secrets or {}).get("session_token", "").strip()
    if raw_token and _CONTROL_CHARS.search(raw_token):
        raise ProviderError("needs_reconnect", "Connect AWS again with a valid Session Token.")
    return _AwsCredentials(access_key_id, secret_clean, region, raw_token or None)


def _effective_region(base_region: str, arguments: Mapping[str, Any]) -> str:
    override = arguments.get("region")
    if override is None:
        return base_region
    if not isinstance(override, str) or override not in _ALLOWED_REGIONS:
        raise ProviderError("failed", f"Unsupported AWS region: {override!r}.")
    return override


def _default_session_factory(
    *,
    aws_access_key_id: str,
    aws_secret_access_key: str,
    aws_session_token: str | None,
    region_name: str,
) -> Any:
    import boto3.session  # pyright: ignore[reportMissingTypeStubs] - boto3 ships no type stubs
    import botocore.session  # pyright: ignore[reportMissingTypeStubs] - botocore ships no type stubs

    botocore_session: Any = botocore.session.Session()
    for name, value in _ISOLATED_SESSION_VARS:
        botocore_session.set_config_variable(name, value)
    session_cls: Any = boto3.session.Session
    return session_cls(
        aws_access_key_id=aws_access_key_id,
        aws_secret_access_key=aws_secret_access_key,
        aws_session_token=aws_session_token,
        region_name=region_name,
        botocore_session=botocore_session,
    )


def _client(session: Any, service: str, region: str) -> Any:
    from botocore.config import (  # pyright: ignore[reportMissingTypeStubs] - botocore ships no type stubs
        Config,
    )

    config = Config(
        retries={"max_attempts": 2, "mode": "standard"},
        connect_timeout=10,
        read_timeout=20,
    )
    return session.client(service, region_name=region, config=config)


def _get_caller_identity(session: Any, _arguments: Json, region: str) -> Json:
    raw = cast(Json, _client(session, "sts", region).get_caller_identity())
    return {
        "account": raw.get("Account", ""),
        "user_id": raw.get("UserId", ""),
        "arn": raw.get("Arn", ""),
        "region": region,
    }


def _list_s3_buckets(session: Any, _arguments: Json, region: str) -> Json:
    raw = cast(Json, _client(session, "s3", region).list_buckets())
    owner = cast(Json, raw.get("Owner") or {})
    buckets = [
        {"name": bucket.get("Name", ""), "creation_date": bucket.get("CreationDate")}
        for bucket in cast(list[Json], raw.get("Buckets") or [])
    ]
    return {
        "owner": {"id": owner.get("ID", ""), "display_name": owner.get("DisplayName", "")},
        "buckets": buckets,
        "count": len(buckets),
    }


def _describe_ec2_instances(session: Any, arguments: Json, region: str) -> Json:
    kwargs: Json = {}
    instance_ids, state, max_results = (
        arguments.get("instance_ids"),
        arguments.get("state"),
        arguments.get("max_results"),
    )
    if instance_ids:
        kwargs["InstanceIds"] = list(instance_ids)
    if state:
        kwargs["Filters"] = [{"Name": "instance-state-name", "Values": [state]}]
    # EC2 DescribeInstances rejects MaxResults when InstanceIds is also specified.
    if max_results is not None and not instance_ids:
        kwargs["MaxResults"] = int(max_results)

    raw = cast(Json, _client(session, "ec2", region).describe_instances(**kwargs))
    instances: list[Json] = [
        {
            "instance_id": inst.get("InstanceId", ""),
            "state": cast(Json, inst.get("State") or {}).get("Name", ""),
            "instance_type": inst.get("InstanceType", ""),
            "private_ip": inst.get("PrivateIpAddress"),
            "public_ip": inst.get("PublicIpAddress"),
            "launch_time": inst.get("LaunchTime"),
            "availability_zone": cast(Json, inst.get("Placement") or {}).get("AvailabilityZone"),
            "tags": {
                str(tag["Key"]): str(tag.get("Value", ""))
                for tag in cast(list[Json], inst.get("Tags") or [])
                if "Key" in tag
            },
        }
        for reservation in cast(list[Json], raw.get("Reservations") or [])
        for inst in cast(list[Json], reservation.get("Instances") or [])
    ]
    if instance_ids and max_results is not None:
        instances = instances[: int(max_results)]
    result: Json = {"region": region, "instances": instances, "count": len(instances)}
    if next_token := raw.get("NextToken"):
        result["next_token"] = next_token
    return result


def _list_ecs_clusters(session: Any, arguments: Json, region: str) -> Json:
    ecs = _client(session, "ecs", region)
    list_kwargs = (
        {"maxResults": int(arguments["max_results"])}
        if arguments.get("max_results") is not None
        else {}
    )
    listed = cast(Json, ecs.list_clusters(**list_kwargs))
    arns = [str(arn) for arn in cast(list[object], listed.get("clusterArns") or [])]
    described = cast(Json, ecs.describe_clusters(clusters=arns)) if arns else {}
    clusters = [
        {
            "cluster_arn": cluster.get("clusterArn", ""),
            "cluster_name": cluster.get("clusterName", ""),
            "status": cluster.get("status", ""),
            "running_tasks_count": cluster.get("runningTasksCount", 0),
            "pending_tasks_count": cluster.get("pendingTasksCount", 0),
            "active_services_count": cluster.get("activeServicesCount", 0),
            "registered_container_instances_count": cluster.get(
                "registeredContainerInstancesCount", 0
            ),
        }
        for cluster in cast(list[Json], described.get("clusters") or [])
    ]
    result: Json = {
        "region": region,
        "cluster_arns": arns,
        "clusters": clusters,
        "count": len(arns),
    }
    if next_token := listed.get("nextToken"):
        result["next_token"] = next_token
    return result


def _list_lambda_functions(session: Any, arguments: Json, region: str) -> Json:
    kwargs = (
        {"MaxItems": int(arguments["max_items"])} if arguments.get("max_items") is not None else {}
    )
    raw = cast(Json, _client(session, "lambda", region).list_functions(**kwargs))
    functions = [
        {
            "function_name": fn.get("FunctionName", ""),
            "function_arn": fn.get("FunctionArn", ""),
            "runtime": fn.get("Runtime"),
            "memory_size": fn.get("MemorySize"),
            "timeout": fn.get("Timeout"),
            "last_modified": fn.get("LastModified"),
            "code_size": fn.get("CodeSize"),
            "description": fn.get("Description", ""),
        }
        for fn in cast(list[Json], raw.get("Functions") or [])
    ]
    result: Json = {"region": region, "functions": functions, "count": len(functions)}
    if next_marker := raw.get("NextMarker"):
        result["next_marker"] = next_marker
    return result


def _describe_rds_instances(session: Any, arguments: Json, region: str) -> Json:
    kwargs: Json = {}
    if db_id := arguments.get("db_instance_identifier"):
        kwargs["DBInstanceIdentifier"] = str(db_id)
    elif arguments.get("max_records") is not None:
        kwargs["MaxRecords"] = int(arguments["max_records"])
    raw = cast(Json, _client(session, "rds", region).describe_db_instances(**kwargs))
    instances = [
        {
            "db_instance_identifier": db.get("DBInstanceIdentifier", ""),
            "engine": db.get("Engine", ""),
            "engine_version": db.get("EngineVersion"),
            "status": db.get("DBInstanceStatus", ""),
            "db_instance_class": db.get("DBInstanceClass", ""),
            "endpoint": (
                {
                    "address": cast(Json, db["Endpoint"]).get("Address"),
                    "port": cast(Json, db["Endpoint"]).get("Port"),
                }
                if isinstance(db.get("Endpoint"), dict)
                else None
            ),
            "multi_az": db.get("MultiAZ"),
            "availability_zone": db.get("AvailabilityZone"),
            "instance_create_time": db.get("InstanceCreateTime"),
        }
        for db in cast(list[Json], raw.get("DBInstances") or [])
    ]
    result: Json = {"region": region, "db_instances": instances, "count": len(instances)}
    if marker := raw.get("Marker"):
        result["marker"] = marker
    return result


def _describe_log_groups(session: Any, arguments: Json, region: str) -> Json:
    kwargs: Json = {}
    if prefix := arguments.get("prefix"):
        kwargs["logGroupNamePrefix"] = str(prefix)
    if arguments.get("limit") is not None:
        kwargs["limit"] = int(arguments["limit"])
    raw = cast(Json, _client(session, "logs", region).describe_log_groups(**kwargs))
    groups = [
        {
            "log_group_name": group.get("logGroupName", ""),
            "arn": group.get("arn", ""),
            "creation_time": group.get("creationTime"),
            "retention_in_days": group.get("retentionInDays"),
            "stored_bytes": group.get("storedBytes"),
        }
        for group in cast(list[Json], raw.get("logGroups") or [])
    ]
    result: Json = {"region": region, "log_groups": groups, "count": len(groups)}
    if next_token := raw.get("nextToken"):
        result["next_token"] = next_token
    return result


def _filter_log_events(session: Any, arguments: Json, region: str) -> Json:
    log_group_name = str(arguments["log_group_name"])
    start_ms, end_ms = arguments.get("start_time_ms"), arguments.get("end_time_ms")
    if start_ms is not None and end_ms is not None and int(end_ms) < int(start_ms):
        raise ProviderError("failed", "end_time_ms must be greater than or equal to start_time_ms.")
    kwargs: Json = {"logGroupName": log_group_name, "limit": int(arguments.get("limit", 100))}
    if filter_pattern := arguments.get("filter_pattern"):
        kwargs["filterPattern"] = str(filter_pattern)
    if start_ms is not None:
        kwargs["startTime"] = int(start_ms)
    if end_ms is not None:
        kwargs["endTime"] = int(end_ms)

    raw = cast(Json, _client(session, "logs", region).filter_log_events(**kwargs))
    events = [
        {
            "event_id": evt.get("eventId", ""),
            "log_stream_name": evt.get("logStreamName", ""),
            "timestamp": evt.get("timestamp"),
            "ingestion_time": evt.get("ingestionTime"),
            "message": evt.get("message", ""),
        }
        for evt in cast(list[Json], raw.get("events") or [])
    ]
    result: Json = {
        "region": region,
        "log_group_name": log_group_name,
        "events": events,
        "count": len(events),
    }
    if next_token := raw.get("nextToken"):
        result["next_token"] = next_token
    return result


def _get_metric_statistics(session: Any, arguments: Json, region: str) -> Json:
    start_dt = _parse_utc_timestamp(arguments["start_time"], "start_time")
    end_dt = _parse_utc_timestamp(arguments["end_time"], "end_time")
    if end_dt <= start_dt:
        raise ProviderError("failed", "end_time must be after start_time.")

    kwargs: Json = {
        "Namespace": str(arguments["namespace"]),
        "MetricName": str(arguments["metric_name"]),
        "StartTime": start_dt,
        "EndTime": end_dt,
        "Period": int(arguments["period"]),
        "Statistics": [str(item) for item in arguments["statistics"]],
    }
    if dimensions := arguments.get("dimensions"):
        kwargs["Dimensions"] = [
            {"Name": str(dim["name"]), "Value": str(dim["value"])} for dim in dimensions
        ]

    raw = cast(Json, _client(session, "cloudwatch", region).get_metric_statistics(**kwargs))
    datapoints = sorted(
        cast(list[Json], raw.get("Datapoints") or []),
        key=lambda point: str(point.get("Timestamp", "")),
    )
    return {
        "region": region,
        "namespace": kwargs["Namespace"],
        "metric_name": kwargs["MetricName"],
        "label": raw.get("Label", ""),
        "datapoints": datapoints,
        "count": len(datapoints),
    }


def _get_cost_and_usage(session: Any, arguments: Json, _region: str) -> Json:
    start_str, end_str = str(arguments["start_date"]), str(arguments["end_date"])
    try:
        start_d, end_d = date.fromisoformat(start_str), date.fromisoformat(end_str)
    except ValueError as error:
        raise ProviderError("failed", f"Invalid YYYY-MM-DD date: {error}") from error
    if end_d <= start_d:
        raise ProviderError("failed", "end_date must be after start_date.")

    granularity = str(arguments["granularity"])
    metrics = [str(item) for item in (arguments.get("metrics") or ["UnblendedCost"])]
    group_by = arguments.get("group_by")
    kwargs: Json = {
        "TimePeriod": {"Start": start_str, "End": end_str},
        "Granularity": granularity,
        "Metrics": metrics,
    }
    if group_by:
        kwargs["GroupBy"] = [{"Type": "DIMENSION", "Key": str(group_by)}]

    # AWS Cost Explorer is served globally from us-east-1 regardless of the default region.
    raw = cast(Json, _client(session, "ce", "us-east-1").get_cost_and_usage(**kwargs))
    results = cast(list[Json], raw.get("ResultsByTime") or [])
    payload: Json = {
        "time_period": {"start": start_str, "end": end_str},
        "granularity": granularity,
        "metrics": metrics,
        "group_by": str(group_by) if group_by else None,
        "results_by_time": results,
        "count": len(results),
    }
    if next_token := raw.get("NextPageToken"):
        payload["next_page_token"] = next_token
    return payload


_HANDLERS: dict[str, _Handler] = {
    "get_caller_identity": _get_caller_identity,
    "list_s3_buckets": _list_s3_buckets,
    "describe_ec2_instances": _describe_ec2_instances,
    "list_ecs_clusters": _list_ecs_clusters,
    "list_lambda_functions": _list_lambda_functions,
    "describe_rds_instances": _describe_rds_instances,
    "describe_log_groups": _describe_log_groups,
    "filter_log_events": _filter_log_events,
    "get_metric_statistics": _get_metric_statistics,
    "get_cost_and_usage": _get_cost_and_usage,
}


def _parse_utc_timestamp(raw: object, field: str) -> datetime:
    if not isinstance(raw, str):
        raise ProviderError("failed", f"{field} must be an ISO-8601 timestamp string.")
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as error:
        raise ProviderError("failed", f"{field} must be a valid ISO-8601 timestamp.") from error
    return parsed.astimezone(UTC) if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _normalize(value: object) -> Any:
    result: Any = value
    if isinstance(value, datetime):
        utc_dt = value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)
        result = utc_dt.isoformat().replace("+00:00", "Z")
    elif isinstance(value, date):
        result = value.isoformat()
    elif isinstance(value, Decimal):
        result = float(value)
    elif isinstance(value, bytes | bytearray):
        result = bytes(value).decode("utf-8", errors="replace")
    elif isinstance(value, dict):
        result = {
            str(k): _normalize(v)
            for k, v in cast(Json, value).items()
            if str(k) not in _WITHHELD_SET
        }
    elif isinstance(value, list | tuple):
        result = [_normalize(item) for item in cast(list[object] | tuple[object, ...], value)]
    return result


def _encoded_size(payload: Json) -> int:
    return len(json.dumps(payload, separators=(",", ":")).encode("utf-8"))


def _bounded_payload(payload: Json, limit: int) -> Json:
    if _encoded_size(payload) <= limit:
        return payload

    for key in _TRUNCATION_KEYS:
        items = payload.get(key)
        if not isinstance(items, list) or not items:
            continue
        rows = cast(list[object], items)
        low, high = 0, len(rows)
        while low < high:
            mid = (low + high + 1) // 2
            candidate = {**payload, key: rows[:mid], "count": mid, "truncated": True}
            if _encoded_size(candidate) <= limit:
                low = mid
            else:
                high = mid - 1
        trimmed = {**payload, key: rows[:low], "count": low, "truncated": True}
        if _encoded_size(trimmed) <= limit:
            return trimmed

    raise ProviderError(
        "failed",
        "AWS returned more data than Atlas's 2 MiB response limit."
        " Narrow your filter or time window.",
    )


def _scrub(text: str, secret_values: tuple[str, ...]) -> str:
    cleaned = text
    for secret in secret_values:
        if secret:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return redact(cleaned)


def _client_error_response(error: Any, *, secret_values: tuple[str, ...]) -> httpx.Response:
    response_body = cast(Json, getattr(error, "response", {}) or {})
    err_info = cast(Json, response_body.get("Error") or {})
    meta = cast(Json, response_body.get("ResponseMetadata") or {})
    code = str(err_info.get("Code") or "ClientError")
    raw_message = str(err_info.get("Message") or str(error))
    status = _ERROR_STATUS.get(code)
    if status is None:
        raw_status = meta.get("HTTPStatusCode")
        status = raw_status if isinstance(raw_status, int) and 400 <= raw_status <= 599 else 400
    return httpx.Response(
        status,
        json={"error": {"code": code, "message": _scrub(raw_message, secret_values)}},
    )


def _botocore_error_response(error: Exception, *, secret_values: tuple[str, ...]) -> httpx.Response:
    return httpx.Response(
        503,
        json={
            "error": {
                "code": type(error).__name__,
                "message": _scrub(str(error), secret_values),
            }
        },
    )
