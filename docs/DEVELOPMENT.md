# Development

## Tests

The logic tests (protocol, conversions, entity definitions, release planning)
need only pytest:

```sh
pip install pytest
./run-tests.sh
```

The Home Assistant integration tests (`tests/integration/`) run when
`pytest-homeassistant-custom-component` is installed and are skipped otherwise.
Locally (Python 3.14):

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
./run-tests.sh
```

GitHub Actions runs both test suites and hassfest on every pull request and
push to `main`.

## Versioning

Versions are strict SemVer. `version` in
`custom_components/vallox_serial/manifest.json` is the single source of truth;
do not add other version constants.

While the project is below `1.0.0`:

- increment the patch version for a backwards-compatible bug fix;
- increment the minor version for a new capability, or for a change that needs
  action from users (entities renamed or removed, changed configuration);
- leave the version unchanged for documentation, tests or CI changes that do
  not alter the installed integration.

After `1.0.0`, incompatible changes take the usual major version.
Pre-release versions (`0.2.0-beta.1`) are published as GitHub pre-releases,
which HACS and the Marketplace offer only when beta versions are enabled.

## Changelog

Every pull request that changes the integration updates
[CHANGELOG.md](../CHANGELOG.md) under the topmost `## Unreleased` section:

- Use `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed` and `Security`
  subsections as applicable; omit empty ones.
- One short line per change, from the user's point of view: what changed,
  and for a fix what was wrong. Reasons, register details, limits and other
  specifics belong in the pull request description or the documentation.
- Group related changes rather than listing commits. Documentation, test and
  CI changes that do not change the integration get no entry.
- Mark breaking changes explicitly and give the required steps.
- Dependency-only updates are not recorded under `Unreleased`; they are listed
  in the release (see below).
- Do not change the version in feature or fix pull requests.

## Releases

A release is a separate pull request that changes only:

1. `version` in `manifest.json`;
2. `CHANGELOG.md`: the `Unreleased` entries move to a new
   `## X.Y.Z - YYYY-MM-DD` section, and an empty `## Unreleased` stays above it.
   Dependency-only updates merged since the previous release are listed once
   each under `### Dependencies`, with the old and new version.

Merging it into `main` publishes the release. The `release` job in
`.github/workflows/validate.yaml` runs after the tests and hassfest pass and
uses `scripts/release_plan.py`:

- a version that already has a `vX.Y.Z` tag publishes nothing;
- a version lower than an existing tag fails;
- a new version needs a dated, non-empty changelog section. The annotated tag
  is placed on the commit that introduced the version, so later commits with
  the same version are not included, and a GitHub release is created with the
  notes of that section.

Do not create version tags or releases by hand. If publication fails after the
tag was pushed, rerun the workflow: it reuses the tag and creates the missing
release.
