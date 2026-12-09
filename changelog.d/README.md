# Changelog fragments

Every pull request brings one file here instead of a version: `<name>.<kind>.md`, for example
`snow-planning.feature.md`. The name is lowercase letters, digits and dashes; the text is English
and says what users notice (one or more paragraphs, Markdown).

| Kind | For | Edge version | Next stable release |
|---|---|---|---|
| `feature` | something new | patch + 1 | minor + 1 |
| `breaking` | a change users have to act on (configuration, removed function) | patch + 1 | minor + 1 |
| `fix` | a bug fixed | patch + 1 | – |
| `docs` | documentation, tests, tidying up | waits for the next version | – |

Nobody edits a version by hand: the check "changelog" in Validate refuses pull requests that change
one. A pull request without anything for the changelog gets the label `no changelog`.

## How versions come about

- After every merge to `main` the workflow **Edge** keeps the pull request "Edge X.Y.Z" (branch
  `bot/version`) up to date: it collects the fragments into a section of `sunflow_app/CHANGELOG.md`
  and raises the patch version. Merging it makes the Supervisor offer the version to Sunflow Edge.
- For a stable release, add the highlights since the last release to `release-highlights.md` here
  (a short list of what users notice), merge the pull request "Edge …", then start the workflow
  **Release** (Actions → Release → Run workflow). It builds the images and opens the pull request
  "Sunflow X.Y.Z": the next minor if a feature or breaking change came since the last stable release,
  else the current Edge version. Merging it offers the update to the stable App; the workflow
  **Publish** then sets the tag and the GitHub release.

The logic is in `tools/version.py`, tested in `tests/test_version_tool.py`.
