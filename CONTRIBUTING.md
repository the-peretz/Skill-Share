# Contributing to Skill-Share

Use synthetic skills, test accounts and a disposable database. Keep customer documents, generated tokens, local settings and provider responses out of commits and issue reports.

1. Start from a clean checkout. Read the [HTTP contract](docs/http.md) and [migration guide](docs/migration.md) before changing shared interfaces.
2. Write a failing test for the observed behavior. Include authorization denial and error handling for new routes.
3. Add an Alembic revision for schema changes. Test a fresh database and an upgrade from the previous release. Never edit a shipped revision.
4. Run `python3 -B -m unittest discover -s tests -v`. Run each applicable `tests/*_smoke.py` separately with Docker available. Keep test projects isolated from your development database.
5. Explain the user-visible change, configuration updates, tests and rollback steps in the pull request. Identify any new dependencies, their licenses and required notices.

Contribute only material you have rights to share under Apache 2.0. Follow the [code of conduct](CODE_OF_CONDUCT.md). Send sensitive reports through the [security process](SECURITY.md).
