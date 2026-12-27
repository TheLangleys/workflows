# homelab-service-release

When one of our own services that the homelab runs has a new release, an agent opens the pull request in `TheLangleys/homelab` that upgrades it. A person merges it: merging deploys to production.

1. [release-watch](release-watch.md) polls each service's releases every 15 minutes and starts this workflow once for each new version. Releases of docs and other packages in the same repositories are left out.
2. The workflow waits up to 30 minutes for the release's container image to be published.
3. It starts a thread in the homelab project, titled `Upgrade <service> to <version> (<run ID>)`. The agent reads the release notes since the version homelab has, makes the change, and opens the pull request, or updates the one already open for that service. Its commits are made as the operator in the workflow's `COMMIT_AS`.
4. The run succeeds when the pull request exists, or when homelab already has the version. Anything else, including a thread still going after two hours, fails the run and sends a notification.
5. After the merge, the same thread wakes, waits for homelab's Apply run, and checks that the service runs the new version and is healthy. It reports in the thread, and sends a notification when something is wrong. It does not fix or roll back anything. This happens after the run has ended, so Dagu does not show it.

Runs go one at a time.

A project does not need to ask homelab for an upgrade after a release. What an upgrade must check or change first belongs in the release notes, which the agent reads.

## Add a service

Copy an entry in `release-watches.yml`. `IMAGE` is the image homelab deploys, without its tag, and `match.tag` must match only the service's own releases. Run `release-watch check`, then add a row to [release-watch](release-watch.md). The first poll only records the releases that are already out.

## Start it by hand

`release-watch replay <watch> <tag>`, such as `release-watch replay trowel 0.4.1`, for a release that came out before its watch was added or whose run failed.
