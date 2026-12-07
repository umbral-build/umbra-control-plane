# umbra-control-plane builder

Public CI runner for the private repository `umbra-me/umbra-control-plane`. It holds no source:
`.github/workflows/ci.yml` checks out one exact private commit on a
GitHub-hosted runner, runs that repository's checks and logs only check
names, pass/fail, test counts and timings. Public repositories get
standard runners free; the private organisations' Actions minutes are spent.

- **Trigger:** `workflow_dispatch` only, by the owner, with `source_sha` (40
  hex) and optional `groups` (comma-separated job names, default `all`).
  Use `scripts/public-ci.py` in `umbra-me/umbra-control-plane`: it
  dispatches, waits, posts `public-ci/<job>` commit statuses on the private
  commit and deletes the run.
- **Credentials:** the `mint` job alone holds the `umbral-ci-reader` GitHub App
  key (`CI_APP_ID`, `CI_APP_PRIVATE_KEY`). It mints one-hour,
  contents:read installation tokens limited to the repositories each job
  needs and passes them sealed with `CI_SEAL_KEY`. Each check job unseals
  its own tokens, checks out the commit and fetches dependencies, then
  revokes the tokens before any check runs.
- **Logs:** private command output goes to files on the runner only.
  Debug logging is refused, retention is one day, only GitHub-owned
  actions pinned to full commit SHAs are allowed, and nothing from the
  private checkout is cached or uploaded.

The workflow, README and `scripts/` are generated for all `umbral-build`
builders by `generator/gen.py` in `umbral-build/umbra-control-plane`;
change them there and regenerate every builder.
