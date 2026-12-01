## Branches

`main` deploys to production on every push, and on `main` the site is still the coming-soon page. Relaunch work lives on the `photo-restore` branch, where `pages/` holds the full site. Relaunch work means #14, every issue whose body names `#14` as its Parent, and any issue that changes the full site (such as #20 and #21).

For relaunch work:

- Start each issue on a new branch cut from the latest `photo-restore`: `git fetch origin && git switch -c <branch> origin/photo-restore`.
- Open its pull request against `photo-restore`: `gh pr create --base photo-restore`.

`photo-restore` merges into `main` at the relaunch, when the developer asks.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for `avantbaker/nishi-design-studio`, managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Uses the default five-role vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `CONTEXT.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
