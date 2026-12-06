# A stand-in cloud computer for the conformance suite: Debian 13 with systemd as PID 1, as on the
# real machine. Run it privileged (nftables, systemd); `conformance/in-docker.sh` does it all.
FROM debian:13@sha256:3cda3ca472ce45507a5109c6a3907093e24d9ae67d55954c9a07a45665dafba2
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends systemd systemd-sysv dbus ca-certificates curl \
    python3 sudo procps iproute2 \
 && apt-get clean \
 && rm -f /etc/systemd/system/*.wants/* /lib/systemd/system/multi-user.target.wants/* \
    /lib/systemd/system/sockets.target.wants/*udev* /lib/systemd/system/sysinit.target.wants/*udev*
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
