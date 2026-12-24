# Repository agent instructions

## Commit messages and comments

- Keep commit messages tight: a subject line, and a body only where the reason
  is not evident from the diff.
- Comments explain what the code cannot: why a constraint exists, what an
  invariant rests on. Never restate the line below.

## Documentation

- `README.md` leads with installation and configuration and states what the
  integration does. Protocol details and design decisions go in
  `docs/ARCHITECTURE.md`, entity takeover in `docs/MIGRATION.md`, tests,
  versioning and releases in `docs/DEVELOPMENT.md`.
- Documentation is in English. Do not describe the integration as a
  replacement for another project.

## Changelog and releases

- Follow [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#changelog): update
  `CHANGELOG.md` under `## Unreleased` in every change, never bump the version
  outside a release pull request, and never create tags or releases by hand.
- A `CHANGELOG.md` entry is one short line from the user's point of view:
  what changed, and for a fix what was wrong. Details go in the pull request.

## Tests

- Keep `protocol.py` and `entity_defs.py` free of Home Assistant imports so the
  logic tests run with pytest alone.
- Run `./run-tests.sh`; with `pytest-homeassistant-custom-component` installed
  it also runs the Home Assistant integration tests.
