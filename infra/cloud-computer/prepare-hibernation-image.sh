#!/usr/bin/env bash
# Retired: the hibernation image is no longer built and hibernation stays off
# (docs/adr/2026-10-29-fast-wake-is-a-firecracker-trial-not-ec2-hibernation.md). Kept, unused.
# Run on a NEW, EMPTY Ubuntu 22.04 x86_64 image builder before normal provision.sh install.
set -euo pipefail
. /etc/os-release
[ "$ID:$VERSION_ID:$(uname -m)" = ubuntu:22.04:x86_64 ] || exit 1
[ ! -e /etc/cloud-computer/key.sha256 ] || { echo 'Use a fresh image builder' >&2; exit 1; }
[ ! -d /data/tasks ] || { echo 'Use a fresh image builder without rep data' >&2; exit 1; }
[ -e /sys/fs/cgroup/cgroup.controllers ] || { echo 'cgroup v2 required' >&2; exit 1; }
touch /etc/cloud/cloud-init.disabled
# Canonical's first boot pins DHCP to the builder's MAC; clones have another ENI and no IMDS.
cat >/etc/netplan/50-cloud-init.yaml <<'NETWORK'
network:
  version: 2
  ethernets:
    atlas:
      match:
        name: "en*"
      dhcp4: true
      dhcp6: true
NETWORK
chmod 0600 /etc/netplan/50-cloud-init.yaml
netplan generate
if command -v snap >/dev/null && snap services amazon-ssm-agent >/dev/null 2>&1; then
  snap stop --disable amazon-ssm-agent
fi
apt-get update -q
apt-get install -y ec2-hibinit-agent linux-aws acpid chrony
printf '%s\n' 'server 169.254.169.123 prefer iburst minpoll 4 maxpoll 4' >/etc/chrony/conf.d/atlas.conf
systemctl enable chrony
# AWS's agent honors its persisted enablement semaphore without contacting IMDS. These images
# are launched only with HibernationOptions.Configured; instance metadata stays disabled.
agent="$(command -v hibinit-agent)"
grep -q 'hibernation-enabled' "$agent" || { echo 'Unsupported hibinit agent layout' >&2; exit 1; }
install -d -m 0700 /var/lib/hibinit-agent
install -m 0600 /dev/null /var/lib/hibinit-agent/hibernation-enabled
install -d -m 0750 /etc/cloud-computer
install -d -m 0755 /opt/cloud-computer
install -m 0644 /dev/null /opt/cloud-computer/hibernation
printf '%s\n' 'GRUB_CMDLINE_LINUX_DEFAULT="$GRUB_CMDLINE_LINUX_DEFAULT nokaslr"' \
  >/etc/default/grub.d/99-atlas-hibernation.cfg
update-grub
systemctl enable hibinit-agent acpid
echo 'Install Atlas, reboot the builder, verify the agent and fence, then stop and image it.'
echo 'Tag the accepted AMI atlas:hibernation-image=ubuntu-22.04; never image rep data.'
