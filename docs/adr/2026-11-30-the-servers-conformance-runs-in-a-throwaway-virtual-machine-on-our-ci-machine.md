# The server's conformance runs in a throwaway virtual machine on our CI machine

Status: accepted (2026-11-30). Follows
`2026-11-30-cis-other-linux-checks-run-on-our-own-ci-machine-too.md`, which left this job on
Blacksmith.

The server workflow's conformance was about 1,600 of the 3,000 vCPU-minutes Blacksmith still
billed per three days once ci.yml's Linux checks ran on our machine. Each of its three parts
(isolation, deploys, migrations) needs a fresh Ubuntu 24.04 machine with root and systemd: it
installs the server, creates users and units, and proves from outside that profiles can't reach
each other. Our machine's runner slots have no root, by design (`infra/ci-runner/README.md`).
Vivek asked on 30 Nov for the job to move (Linear ESO-618).

A try-out that day ran each part inside a QEMU/KVM virtual machine, started by a user who could
open `/dev/kvm` and nothing else, and all three passed. On a stock Ubuntu cloud image they took
about a minute longer than on Blacksmith (isolation 349 s against 242-256 s, deploys 476 s
against 414-442 s, migrations 230 s against 174-186 s), most of it fetching the server's packages
from Ubuntu's mirror; boot to SSH took 8-10 s.

## Decision

- **A virtual machine per job, root only inside it.** `infra/ci-runner/vm.sh up` boots Ubuntu
  24.04 from a copy-on-write overlay of the image `setup.sh` keeps read-only for every slot, with
  4 vCPUs and 12 GB (under the slot's 15 GB, which holds the machine's memory too), user-mode
  networking and SSH on a free loopback port, and copies the workspace in. The slot gets only the
  `kvm` group (`SupplementaryGroups=kvm`). The job's end takes the machine with it:
  `clean-after-job.sh` kills what the job left running and the runner empties `RUNNER_TEMP`.
- **The same steps on both.** The job's default shell is `bash infra/ci-runner/vm.sh step {0}`:
  a step runs in the virtual machine, as `runner` in the copied workspace, once one is up, and
  right on the runner otherwise, as `bash -e` either way. Each step keeps its name and its log,
  and Blacksmith runs them as before.
- **Chosen as the other workflows choose.** A `where` job names the machine
  (`scripts/own_runners.py`); the job runs there while it is up, on Blacksmith's 4-vCPU runner
  otherwise, and on Blacksmith when `where` failed.
- **No apt cache on our machine.** The cache steps are Blacksmith's; the virtual machine fetches
  the packages each run, which costs our machine time and Blacksmith nothing.

## Consequences

- Each part is about a minute slower, and three slots are held about five to eight minutes each
  run. Ubuntu's mirror once swung thirteenfold within ten minutes in the try-out; the job's
  30-minute limit holds it.
- The image ages until `setup.sh` runs again, which fetches Ubuntu's newest; an old image only
  means more for apt to fetch.
- A job could start a virtual machine of its own on any slot: `/dev/kvm` gives that and no more,
  inside the slot's cores and memory.

## Considered Options

- **A pre-baked image holding the server's packages.** The try-out's baked image brought each part
  to Blacksmith's time (isolation 263-268 s, deploys 419-471 s, migrations 165 s), at the cost of
  a bake to keep in step with `provision-ec2.sh`'s packages. Left for when the minute matters.
- **A system container (LXD, systemd-nspawn).** Lighter, but needs root or a privileged daemon on
  the host, and a container shares the host's kernel, which the isolation checks test.
- **Keep it on Blacksmith.** Half the remaining bill.
