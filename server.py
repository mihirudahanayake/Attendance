import json
import os
import sqlite3
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parent
DATABASE = ROOT / "duty-calculator.sqlite3"
MAX_REQUEST_SIZE = 10 * 1024 * 1024


def initialize_database():
    with sqlite3.connect(DATABASE) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS app_state (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                state_json TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


class AppHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def send_json(self, status, payload):
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        request_path = urlsplit(self.path).path
        if request_path != "/api/state":
            if request_path in ("/", "/index.html"):
                return super().do_GET()
            self.send_error(404, "Not found")
            return

        try:
            with sqlite3.connect(DATABASE) as connection:
                row = connection.execute(
                    "SELECT state_json FROM app_state WHERE id = 1"
                ).fetchone()
            self.send_json(200, {"state": json.loads(row[0]) if row else None})
        except (sqlite3.Error, json.JSONDecodeError):
            self.log_error("Could not read the SQLite database")
            self.send_json(500, {"error": "Could not read the database."})

    def do_PUT(self):
        if urlsplit(self.path).path != "/api/state":
            self.send_json(404, {"error": "Not found."})
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json(400, {"error": "Invalid content length."})
            return
        if content_length <= 0 or content_length > MAX_REQUEST_SIZE:
            self.send_json(413, {"error": "Request body is missing or too large."})
            return

        try:
            state = json.loads(self.rfile.read(content_length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.send_json(400, {"error": "Request body must be valid JSON."})
            return
        if (
            not isinstance(state, dict)
            or not isinstance(state.get("members"), list)
            or not isinstance(state.get("months"), list)
            or not isinstance(state.get("entries"), list)
            or not isinstance(state.get("settings"), dict)
        ):
            self.send_json(400, {"error": "State must contain members, months, entries, and settings."})
            return

        try:
            with sqlite3.connect(DATABASE) as connection:
                connection.execute(
                    """
                    INSERT INTO app_state (id, state_json, updated_at)
                    VALUES (1, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(id) DO UPDATE SET
                        state_json = excluded.state_json,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (json.dumps(state, ensure_ascii=False),),
                )
            self.send_json(200, {"ok": True})
        except sqlite3.Error:
            self.log_error("Could not save the SQLite database")
            self.send_json(500, {"error": "Could not save the database."})

    def log_message(self, format, *args):
        print("%s - %s" % (self.address_string(), format % args))


def main():
    initialize_database()
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("127.0.0.1", port), AppHandler)
    print(f"Duty & OT Calculator running at http://127.0.0.1:{port}")
    print(f"SQLite database: {DATABASE}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
