# RepoPulse Board

A dependency-free, local-first issue board for small software projects. Track tasks across four workflow stages, prioritize work, assign tasks, and see changes arrive in another browser tab without refreshing.

RepoPulse is a working prototype, not a production multi-user service or a GitHub integration.

## Features

- Create, edit, delete, filter, search, and assign issues.
- Backlog, In progress, Review, and Done columns with live counts.
- Server-Sent Events (SSE) synchronize board snapshots between connected clients.
- SQLite stores issues and recent activity across restarts.
- Responsive, keyboard-accessible native browser controls.
- Python integration tests and a GitHub Actions test workflow.
- No paid API keys or third-party application dependencies.

## Quick start

Requirements: Python 3.11+ and a modern browser.

```sh
python app.py --demo
```

Open http://127.0.0.1:8000. Run without `--demo` to start with an empty database. To test real-time updates, open the same URL in two tabs, create an issue in one, and watch it appear in the other.

Use another port or database:

```sh
python app.py --port 8080 --db my-board.sqlite3
```

On Windows, use `py -3 app.py --demo` if `python` is not available.

## Architecture

```mermaid
flowchart LR
    A[Browser client A] -->|HTTP JSON writes| B[Python threaded HTTP server]
    C[Browser client B] -->|HTTP JSON writes| B
    B -->|Validated transaction| D[(SQLite)]
    B -->|SSE snapshot| A
    B -->|SSE snapshot| C
```

Each successful write creates an activity record and broadcasts the current snapshot. A new or reconnecting client receives the latest state. The in-memory event bus retains at most one pending snapshot per connection and supports up to 32 concurrent live connections. It is designed for a single running server process, not distributed deployment.

## API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | /health | Server health |
| GET | /api/board | Current tasks and recent activity |
| GET | /api/events | SSE live board stream |
| POST | /api/tasks | Create task |
| PATCH | /api/tasks/:id | Edit task |
| DELETE | /api/tasks/:id | Remove task |

Example:

```sh
curl -X POST http://127.0.0.1:8000/api/tasks \
  -H 'Content-Type: application/json' \
  -d '{"title":"Write documentation","priority":"High"}'
```

## Tests

```sh
python -m unittest discover -s tests -v
```

The test suite checks real HTTP requests, two independent live streams, SQLite persistence, invalid input, cross-origin write rejection, static assets and health endpoint.

## Limitations / deployment

- The server binds to loopback only and has **no user authentication or authorization**. Anyone with access to its endpoints can change the board.
- No remote hosting, encrypted transport, GitHub API integration, account management, or multi-tenant capabilities are included.
- Real-time collaboration works between browser tabs/clients connected to the same server. It does not synchronize independent machines without a properly secured deployment.
- The standard-library HTTP server is intentionally a local development server. Before exposing it to a network, use a production-grade application server and add access controls, HTTPS, rate limits, backups, origin protections, audit attribution, and scalable event delivery.
- Concurrent updates to the same issue follow last-write-wins semantics. There is no optimistic conflict detection.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Report reproducible problems and test changes. Review and understand the code before adopting it. The initial implementation was generated with AI assistance; maintainers should review it, make substantive improvements, and accurately describe their own contributions.

## License

MIT. See [LICENSE](LICENSE).
