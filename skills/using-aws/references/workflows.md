# AWS task procedures

## Cost analysis

1. Call `SearchAppActions` with `app="aws"` to confirm exact action schemas.
2. Call `get_cost_and_usage` with `start_date` and `end_date` (`YYYY-MM-DD`, end exclusive), `granularity` (`DAILY` or `MONTHLY`), and optional `group_by` (`SERVICE`, `REGION`, `INSTANCE_TYPE`, or `LINKED_ACCOUNT`). Cost Explorer routes to `us-east-1` automatically.

## CloudWatch logs and metrics

1. Call `describe_log_groups` with a `prefix` (such as `/aws/lambda/` or `/ecs/`) to find the exact log group name.
2. Call `filter_log_events` with `log_group_name`, an optional `filter_pattern`, and bounded `start_time_ms`, `end_time_ms`, and `limit`.
3. Call `get_metric_statistics` with `namespace`, `metric_name`, ISO-8601 `start_time` and `end_time`, `period` (a multiple of 60), `statistics`, and optional `dimensions`.

## Read-only infrastructure audits

1. Call `get_caller_identity` to confirm the connected AWS account and IAM principal.
2. Inspect inventory with `describe_ec2_instances`, `list_ecs_clusters`, `list_lambda_functions`, `describe_rds_instances`, and `list_s3_buckets` (passing an optional commercial `region` override when inspecting another region).
3. Keep all AWS operations read-only and report recommended changes for the user's ops owner.
