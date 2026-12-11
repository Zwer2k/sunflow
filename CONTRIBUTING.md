# Contributing to Sunflow

**English** · [Deutsch](CONTRIBUTING.de.md)

Thanks for helping. Sunflow is a private project of its maintainer (@Zwer2k); these rules keep
`main` working and the version history clean.

## Pull requests

- `main` is changed by pull requests only. Work on a branch of your own (in this repository or a
  fork), push it and open a pull request against `main`. Never push to `main`, never commit to
  someone else's branch unless asked.
- One topic per pull request. Small ones are reviewed faster.
- Fill in the template: what changes for users, how you tested it, what is left open.
- Every pull request brings a changelog fragment `changelog.d/<name>.<kind>.md` (kind `feature`,
  `fix`, `breaking` or `docs`, English, what users notice). See [changelog.d/README.md](changelog.d/README.md).
  A pull request with nothing for the changelog gets the label `no changelog`.
- Never edit a version (`sunflow_app_edge/config.yaml`, `sunflow_app/config.yaml`,
  `backend/pyproject.toml`, `backend/sunflow/__init__.py`, `custom_components/sunflow_ems/manifest.json`)
  and never write into `sunflow_app/CHANGELOG.md`: the workflows Edge and Release do that.
- Do not amend, squash or rebase commits that are already in an open pull request: reviewers follow
  the history. Merge `main` into your branch to resolve conflicts.
- Never commit local data: `sunflow log/`, `sunflow export/`, `sunflow-export/`, tokens, keys or
  personal data (addresses, coordinates, names, serial numbers).

## Checks

Before you open a pull request:

- `backend/.venv/bin/pytest tests -q` passes (all tests).
- New behaviour has tests; tests use no branching (parametrize with `pytest.param(..., id=...)`)
  and type-annotated parameters.
- The workflow **Validate** runs on every pull request: `changelog`, `hacs`, `hassfest` and `image`.
  All of them must pass before a merge.
- For the EEBUS service (`eebus/`): `go vet ./...`, `go test ./...` and `gofmt -l .`; see the
  section in [CLAUDE.md](CLAUDE.md).

## Merging and versions

| Pull request | Who merges | When |
|---|---|---|
| Your own change | the maintainer | after review, all checks green |
| A change by the maintainer or an assistant working for them | the maintainer, or the assistant if the maintainer allowed it | all checks green |
| "Edge X.Y.Z" (by the workflow Edge) | the maintainer only, or on their request | when a version should ship to Sunflow Edge |
| "Sunflow X.Y.Z" (by the workflow Release) | the maintainer only | when a stable release ships |

How Edge and stable versions come about is described in the [README](README.md#releasing) and in
[changelog.d/README.md](changelog.d/README.md).

## Code and texts

- Build generically: device and integration knowledge belongs in profiles and schemas, not in
  `if integration == …` branches. Everything a device may lack is optional.
- Signs: battery + = charge, grid + = import. Power in W, energy in Wh, times in UTC.
- Never write to real devices without the owner's consent; device tests run as a dry run.
- UI texts are German in the code, with an English translation in `frontend/src/locales/en/` or
  `backend/sunflow/locales/en.json`. Documentation is kept in German (`docs/`) and English (`docs/en/`).
- Log what users need in the App's log (errors, workarounds, changes of state), once when it starts
  and once when it ends; never tokens or personal data.
- Take over code only from licence-compatible projects (MIT, BSD, Apache-2.0, ISC) and keep their
  notices; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

The full set of rules, also followed by AI assistants, is in [CLAUDE.md](CLAUDE.md).

## Assistants

Changes made with an AI assistant are welcome; a human reviews and answers for every change. An
assistant opens no issues, comments or pull requests on its own, and writes nothing to someone
else's issue or pull request without the maintainer reviewing the text.
