"""RepoPulse Board — local-first issue board with live Server-Sent Events."""
from __future__ import annotations

import argparse
import json
import queue
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
STATUSES = ("Backlog", "In progress", "Review", "Done")
PRIORITIES = ("Low", "Normal", "High")
FIELDS = {"title", "description", "status", "priority", "assignee"}
MAX_BODY = 16_384


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate(data, partial=False):
    if not isinstance(data, dict) or set(data) - FIELDS:
        raise ValueError("Invalid task fields")
    defaults = {"title": "", "description": "", "status": "Backlog",
                "priority": "Normal", "assignee": ""}
    result = {} if partial else defaults.copy()
    for key, value in data.items():
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text")
        result[key] = value.strip()
    for key, limit in {"title": 120, "description": 1000, "assignee": 50}.items():
        if key in result and len(result[key]) > limit:
            raise ValueError(f"{key} exceeds {limit} characters")
    if "title" in result and not result["title"]:
        raise ValueError("A title is required")
    if "status" in result and result["status"] not in STATUSES:
        raise ValueError("Invalid status")
    if "priority" in result and result["priority"] not in PRIORITIES:
        raise ValueError("Invalid priority")
    if partial and not result:
        raise ValueError("No changes provided")
    return result


class Board:
    def __init__(self, path):
        self.path = str(path)
        self.lock = threading.RLock()
        self.subscribers = set()
        self.revision = 0
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS tasks (
                  id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL,
                  status TEXT NOT NULL, priority TEXT NOT NULL, assignee TEXT NOT NULL,
                  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS activity (
                  id INTEGER PRIMARY KEY AUTOINCREMENT, message TEXT NOT NULL,
                  created_at TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def _snapshot(self):
        with self.connect() as db:
            tasks = [dict(r) for r in db.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC, id")]
            activity = [dict(r) for r in db.execute(
                "SELECT * FROM activity ORDER BY id DESC LIMIT 20")]
        return {"revision": self.revision, "tasks": tasks, "activity": activity}

    def snapshot(self):
        with self.lock:
            return self._snapshot()

    def subscribe(self):
        with self.lock:
            if len(self.subscribers) >= 32:
                raise OverflowError("Live connection limit reached")
            channel = queue.Queue(maxsize=1)
            channel.put_nowait(self._snapshot())
            self.subscribers.add(channel)
            return channel

    def unsubscribe(self, channel):
        with self.lock:
            self.subscribers.discard(channel)

    def _publish(self):
        self.revision += 1
        snapshot = self._snapshot()
        for subscriber in self.subscribers:
            try:
                subscriber.get_nowait()
            except queue.Empty:
                pass
            subscriber.put_nowait(snapshot)
        return snapshot

    def mutate(self, action, data=None, task_id=None):
        with self.lock:
            with self.connect() as db:
                if action == "create":
                    fields = validate(data)
                    task_id = uuid4().hex
                    timestamp = now()
                    db.execute("""INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                               (task_id, fields["title"], fields["description"], fields["status"],
                                fields["priority"], fields["assignee"], timestamp, timestamp))
                    message = f'Created: {fields["title"]}'
                else:
                    old = db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
                    if old is None:
                        raise KeyError("Task not found")
                    if action == "update":
                        fields = validate(data, partial=True)
                        for field, value in fields.items():
                            # field is restricted by validate() to a fixed allowlist.
                            db.execute(f"UPDATE tasks SET {field}=? WHERE id=?", (value, task_id))
                        db.execute("UPDATE tasks SET updated_at=? WHERE id=?", (now(), task_id))
                        message = f'Updated: {fields.get("title", old["title"])}'
                        if "status" in fields and fields["status"] != old["status"]:
                            message += f' → {fields["status"]}'
                    elif action == "delete":
                        db.execute("DELETE FROM tasks WHERE id=?", (task_id,))
                        message = f'Deleted: {old["title"]}'
                    else:
                        raise ValueError("Invalid operation")
                db.execute("INSERT INTO activity (message, created_at) VALUES (?, ?)", (message, now()))
                db.execute("DELETE FROM activity WHERE id NOT IN "
                           "(SELECT id FROM activity ORDER BY id DESC LIMIT 200)")
            return self._publish()


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, board):
        self.board = board
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "RepoPulse/0.1"

    def send_bytes(self, code, content, content_type):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self'; "
                         "img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, code, value):
        self.send_bytes(code, json.dumps(value, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        path = urlparse(self.path).path
        static = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/style.css": ("style.css", "text/css")}
        if path in static:
            file, kind = static[path]
            self.send_bytes(200, (ROOT / "web" / file).read_bytes(), kind + "; charset=utf-8")
        elif path == "/api/board":
            self.send_json(200, self.server.board.snapshot())
        elif path == "/api/events":
            self.events()
        elif path == "/health":
            self.send_json(200, {"status": "ok"})
        else:
            self.send_json(404, {"error": "Not found"})

    def events(self):
        try:
            channel = self.server.board.subscribe()
        except OverflowError:
            self.send_json(503, {"error": "Live connection limit reached"})
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.connection.settimeout(15)
            while True:
                try:
                    snapshot = channel.get(timeout=10)
                    payload = "data: " + json.dumps(snapshot, ensure_ascii=False) + "\n\n"
                except queue.Empty:
                    payload = ": heartbeat\n\n"
                self.wfile.write(payload.encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
            pass
        finally:
            self.server.board.unsubscribe(channel)
            self.close_connection = True

    def read_data(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Content-Type must be application/json")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= MAX_BODY:
            raise ValueError("Invalid request size")
        return json.loads(self.rfile.read(length))

    def change(self, action):
        path = urlparse(self.path).path
        task_id = None
        # Browser writes must come from the same origin. CLI clients can omit Origin.
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{self.headers.get('Host')}":
            self.close_connection = True
            self.send_json(403, {"error": "Cross-origin writes are not allowed"})
            return
        if action == "create" and path != "/api/tasks":
            self.close_connection = True
            self.send_json(404, {"error": "Not found"})
            return
        if action != "create":
            parts = path.split("/")
            if len(parts) != 4 or parts[:3] != ["", "api", "tasks"] or not parts[3]:
                self.close_connection = True
                self.send_json(404, {"error": "Not found"})
                return
            task_id = parts[3]
        try:
            data = None if action == "delete" else self.read_data()
            snapshot = self.server.board.mutate(action, data, task_id)
            self.send_json(201 if action == "create" else 200, snapshot)
        except (ValueError, UnicodeError) as error:
            self.close_connection = True
            self.send_json(400, {"error": str(error)})
        except KeyError:
            self.send_json(404, {"error": "Task not found"})

    def do_POST(self):
        self.change("create")

    def do_PATCH(self):
        self.change("update")

    def do_DELETE(self):
        self.change("delete")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db", default=str(ROOT / "repopulse.sqlite3"))
    parser.add_argument("--demo", action="store_true", help="Seed an empty board with example tasks")
    args = parser.parse_args()
    board = Board(args.db)
    if args.demo and not board.snapshot()["tasks"]:
        for task in [
            {"title": "Document install steps", "description": "Check the instructions on a clean environment.", "status": "Backlog", "priority": "Normal"},
            {"title": "Improve input validation", "description": "Handle invalid fields without crashing.", "status": "In progress", "priority": "High"},
            {"title": "Review API changes", "description": "Verify endpoints and event delivery.", "status": "Review", "priority": "Normal"},
            {"title": "Create initial project structure", "status": "Done", "priority": "Low"},
        ]:
            board.mutate("create", task)
    server = Server(("127.0.0.1", args.port), board)
    print(f"RepoPulse Board: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
