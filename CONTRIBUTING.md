# Contributing to RepoPulse Board

1. Discuss the problem or open an issue with expected behavior, actual behavior, and steps to reproduce.
2. Create a branch for a focused change.
3. Add a test for new behavior or a regression fix.
4. Run `python -m unittest discover -s tests -v`.
5. Open a pull request with a concise description and any known limitations.

Suggested starter work: add optimistic concurrency checks, task labels, export/import, or tests for SSE reconnects. Do not submit credentials, personal records, generated fake activity, or secret database files.

For potential security issues, do not include sensitive data in a public issue. Contact the maintainer privately if a contact method is available. The prototype is loopback-only and is not suitable for direct public deployment.
