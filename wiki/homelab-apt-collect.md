# homelab-apt-collect

Records which APT updates are available on each Ubuntu and Debian host in the homelab inventory, so they can be triaged before a maintenance window. It refreshes the package index on each host and installs nothing. CachyOS workstations are not covered.

It has no schedule. Start it from Dagu, or with `dagu start --config /etc/dagu/config.yml /workflows/local/dags/homelab-apt-collect.yml`. `HOSTS` takes an Ansible host pattern, such as `m1-1295.internal`, and defaults to every managed host.

The run's log has one line for each host. A host that cannot be reached, or whose index cannot be refreshed, fails the run and sends a notification. The other hosts are still recorded.

## Snapshots

Each host's snapshots are in `~/.local/state/homelab-apt-collect/<host>/<UTC time>.json`. They stay out of this repository because it is public.

- `updates` lists every available update: installed and candidate versions, where it comes from, and its download size.
- `changes` compares that list with the snapshot named in `previous_snapshot`. An update that is no longer listed may have been installed or withdrawn, so check the host before calling it applied.
- `reboot_required` is true when the host has asked for a reboot.

The hosts and their SSH keys come from the homelab checkout at `/workspace/homelab/homelab/main`.
