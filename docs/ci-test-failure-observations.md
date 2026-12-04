# CI test failure observations

The observation window is December 3 through the start of December 17, 2026 UTC. Record
what failed, what the evidence says it detected, and the change that fixed it. Review
change detectors at the end of the window. Keep coverage for authorization, privacy,
migrations and concurrency.

| Date UTC | What failed | What it detected | Evidence |
| --- | --- | --- | --- |
| Dec 3 | Parallel TLC runs collided while extracting a library module. | A concurrency regression in the formal runner. Each invocation now has private temporary and state directories. | [Formal runner](https://github.com/esoteria-hq/atlas/pull/11) |
| Dec 3 | The push-hook tests could no longer load the standalone formal script in their temporary repository. | A runner regression caused by importing code unavailable in the standalone checkout. CPU affinity now comes from the standard library. | [Formal runner](https://github.com/esoteria-hq/atlas/pull/11) |
| Dec 3 | Two pytest subprocesses raced while cleaning up `pytest-current`. | A fixture isolation failure. The probe now gives each subprocess its own pytest directory. | [Shard database fixture](https://github.com/esoteria-hq/atlas/pull/12) |
| Dec 3 | Loading the shard runner from the common test fixture made the selector infer a repository-wide file walk. | A selection regression. The fixture now reads the shard directory directly from the process environment. | [Shard database fixture](https://github.com/esoteria-hq/atlas/pull/12) |
| Dec 3 | The feed privacy case inspected the latest cloud transport request. A heartbeat could arrive after the feed read. | An incidental ordering change. The assertion now identifies the feed request and still checks the private URL behavior. | [Failed job](https://github.com/esoteria-hq/atlas/actions/runs/47189636813/job/144551399662) · [Fix](https://github.com/esoteria-hq/atlas/pull/19) |
| Dec 3 | A Python file assigned to a merge shard could produce no test results while the rest of the shard passed. | A coverage regression. The gate now rejects the missing file result. | [File coverage gate](https://github.com/esoteria-hq/atlas/pull/24) |
| Dec 3 | A private-fill leak assertion matched digits from the local server's port. | An incidental fixture value. The test still checks the snapshot URL and checks output for leaked credentials. | [Private-fill case](https://github.com/esoteria-hq/atlas/pull/31) |
| Dec 3 | The autocomplete fixture could show a suggestion during typing, so removing the wait could still pass. | A coverage regression reproduced by removing the wait. The original intermittent missing suggestion has an unconfirmed cause. | [Delayed suggestion case](https://github.com/esoteria-hq/atlas/pull/38) |
| Dec 3 | A second pytest session could count a previous session's results as proof that an empty file ran. | A coverage regression. The second session now fails and names its empty file. | [Session result isolation](https://github.com/esoteria-hq/atlas/pull/42) |
| Dec 4 | Trail records captured their date before UTC midnight and the API read the date after it. | An incidental clock change. The test now shares a fixed boundary clock across the fixtures and request, and asserts day and month filtering. | [Failed job](https://github.com/esoteria-hq/atlas/actions/runs/47231593350/job/144699908882) · [Fix](https://github.com/esoteria-hq/atlas/pull/47) |

## CI infrastructure failures

| Date UTC | What failed | What the run showed | Evidence |
| --- | --- | --- | --- |
| Dec 4 | The uv setup action timed out while resolving the latest version. | The shard had a usable version in its tool cache. Pinning the observed version let the same action reach the cached tool when the manifest connection was unavailable. | [Failed job](https://github.com/esoteria-hq/atlas/actions/runs/47234010525/job/144708337472) · [Pin](https://github.com/esoteria-hq/atlas/pull/49) |
| Dec 4 | The final gate failed to read job metadata on two PRs and one merge candidate. | The test jobs passed. Direct reads reproduced GitHub HTTP 502s. The candidate's artifacts accounted for all 1,648 Python files and all 699 desktop files. The gate stayed red because it could not verify job budgets against the run metadata. | [Cloud split gate](https://github.com/esoteria-hq/atlas/actions/runs/47234333164/job/144716467556) · [uv gate](https://github.com/esoteria-hq/atlas/actions/runs/47234815908/job/144716766606) · [Merge gate](https://github.com/esoteria-hq/atlas/actions/runs/47236280601/job/144721752015) |
