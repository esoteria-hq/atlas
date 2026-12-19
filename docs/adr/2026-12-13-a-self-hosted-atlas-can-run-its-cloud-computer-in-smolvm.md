# A self-hosted Atlas can run its cloud computer in smolvm

Status: accepted (2026-12-13).

Self-hosted Atlas previously forced a split between browser-only Atlas's Chrome (`--this-computer`,
which refuses terminal, files, desktop, and coding jobs) and `atlas cloud-computer docker`
(`docs/adr/2026-11-28-a-self-hosted-atlas-runs-its-cloud-computer-in-docker.md`), which requires a
Docker daemon and a `--privileged` container sharing the host kernel.

## Decision

- **Hardware-isolated microVM without Docker.** `atlas cloud-computer smolvm`
  (`atlas/cloud_computer_smolvm.py`) runs Atlas's full cloud-computer stack (Chrome, `Xvnc`,
  `openbox`, `bubblewrap` terminal runner, coding jobs, and guest `nftables`) inside a `smolvm`
  microVM (`libkrun` + `libkrunfw`) using native OS hypervisors: Apple Hypervisor.framework on
  Apple Silicon Macs, KVM on Linux, and Windows Hypervisor Platform on Windows x64. Nothing in
  `cloud_computer/` or `cloud_computer/wire.json` changes for it.
- **On-demand verified runtime download, not bundled.** Because `smolvm` release archives bundle
  `libkrunfw` (LGPL-2.1 / GPL-2.0 Linux kernel) and `crun` (GPL-2.0), Atlas does not add
  `smolmachines` to `pyproject.toml` dependencies. `atlas/smolvm_runtime.py` discovers an installed
  `smolvm` on `PATH` (or `ATLAS_SMOLVM_BIN`) or downloads the SHA-256-pinned `v1.41.1` release
  archive on demand into `paths.smolvm_dir()`.
- **Systemd-free guest supervision with two network walls.** Inside the microVM,
  `infra/cloud-computer/smolvm/entrypoint.py` supervises `tinyproxy`, `Xvnc`, `openbox`,
  `cloud-computer terminal-runner --sandbox`, and `cloud-computer serve`, and `provision.sh` skips
  `systemctl` calls when `/run/systemd/system` is absent. Two independent walls isolate the guest:
  `smolvm --block-private` blocks host loopback, LAN, RFC1918, and cloud metadata at the VMM layer,
  while guest `nftables` (`cloud-computer.nft` running in the guest Linux kernel with zero host
  privileges) preserves `cc-terminal` vs `cc-browser` loopback isolation.
- **Checkpoints, pause/resume, and key rotation.** The microVM starts with `--branchable`, stores
  state under `paths.smolvm_dir() / "state"`, exposes `status`, `stop`, `pause`, `resume`,
  `checkpoint`, `rewind`, and `remove` subcommands, rotates the bearer key on every connect/rewind,
  and updates the profile config only after `GET /activity` returns HTTP 200.
- **Keep fallbacks.** `smolvm v1.41.1` does not ship prebuilt runtimes for Intel Macs
  (`darwin-x86_64`) or Windows ARM64, and Linux requires read/write access to `/dev/kvm`. Preflight
  fails cleanly with actionable guidance to use `atlas cloud-computer docker` or Atlas's Chrome.

## Empirical Evidence (Linux x86_64, `smolvm v1.41.1`, 2026-12-13)

Measured head-to-head against `atlas cloud-computer docker` on Debian 13 (32-core host, ext4 root):

- **Conformance suite inside `smolvm`:** 6/6 passed (`browsing.py` 4.62 s, `data_analysis.py`
  0.89 s, `native_desktop.py` 3.20 s, `coding_job.py --agent atlas` 14.91 s,
  `credential_isolation.py` 0.47 s, `network.py` 0.37 s).
- **Cold start to `GET /activity` 200:** `2.722 s` median (`2.688..2.782 s`, n=5, 0 errors) vs
  Docker's `3.426 s` (`3.272..3.768 s`, n=5) — 20.5% faster; primary limiter is Python/Uvicorn
  cold-start (`~1.77 s`).
- **New microVM capabilities (unavailable in Docker):** CoW live branch `0.743 s` median (n=3);
  incremental `--store` checkpoint `5.507 s` median (`0.33 s` live pause, `68..109 MiB` delta, n=5);
  pause `6.700 s` / resume `6.414 s` (n=5); checkpoint rewind `24.486 s` on non-reflink ext4
  (bound by copying `5.8 GiB` without `FICLONE`), with Chrome, `Xvnc`, and `bwrap` verified healthy
  after every rewind and resume.

## Consequences

- **Stronger host boundary:** Escaping Chrome or `bubblewrap` lands inside a separate guest Linux
  kernel rather than a `--privileged` host-kernel container, and `--block-private` blocks private
  networks even from guest `root`.
- **Higher Linux host RSS than native Docker:** Measured `699 MiB` idle and `1,687 MiB` with Chrome
  active vs Docker's `178 MiB` / `514 MiB`, because guest Linux page cache remains resident in KVM
  mmap.
- **Platform prerequisites:** Linux users must be in the `kvm` group (`/dev/kvm` read/write); Intel
  Mac and Windows ARM64 remain on `--this-computer` or Docker.
