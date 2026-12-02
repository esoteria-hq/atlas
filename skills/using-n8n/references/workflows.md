# n8n task procedures

## Discover exposed workflows

Search app=n8n for the exact administrator-exposed workflow and inspect its current inputs. A
workflow description alone is not evidence of the underlying effects or destinations.

## Run requested work

Read available workflow metadata and identify concrete records, recipients and costs before
invocation. Respect the applicable action review and preserve the execution ID; never call an
opaque workflow as if it were a harmless read.

## Track execution

Use supported execution/status reads for the retained run ID. Distinguish queued, running,
failed and completed results, and inspect the actual output before reporting the user outcome.
