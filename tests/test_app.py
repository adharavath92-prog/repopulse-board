import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from app import Board, Server


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.board = Board(self.path)
        self.server = Server(("127.0.0.1", 0), self.board)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temp.cleanup()

    def api(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=4)
        try:
            hdr = dict(headers or {})
            if body is not None:
                hdr["Content-Type"] = "application/json"
            conn.request(method, path, json.dumps(body) if body is not None else None, hdr)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def live(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=4)
        conn.request("GET", "/api/events")
        response = conn.getresponse()
        self.assertEqual(response.status, 200)
        return conn, response

    @staticmethod
    def event(response):
        while True:
            line = response.readline()
            if not line:
                raise EOFError("Event stream closed")
            if line.startswith(b"data: "):
                return json.loads(line[6:])

    def test_lifecycle_and_persistence(self):
        status, result = self.api("POST", "/api/tasks", {"title": "Test task"})
        self.assertEqual(status, 201)
        task = result["tasks"][0]
        path = "/api/tasks/" + task["id"]
        status, result = self.api("PATCH", path, {"status": "Done"})
        self.assertEqual(status, 200)
        self.assertEqual(result["tasks"][0]["status"], "Done")
        self.assertEqual(Board(self.path).snapshot()["tasks"][0]["status"], "Done")
        status, result = self.api("DELETE", path)
        self.assertEqual(status, 200)
        self.assertEqual(result["tasks"], [])
        self.assertEqual(len(result["activity"]), 3)

    def test_two_independent_clients_receive_real_time_updates(self):
        c1, r1 = self.live()
        c2, r2 = self.live()
        try:
            self.assertEqual(self.event(r1)["tasks"], [])
            self.assertEqual(self.event(r2)["tasks"], [])
            status, data = self.api("POST", "/api/tasks", {"title": "Broadcast"})
            self.assertEqual(status, 201)
            for stream in (r1,r2):
                self.assertEqual(self.event(stream),data)
            path = "/api/tasks/" + data["tasks"][0]["id"]
            status, data = self.api("PATCH",path,{"status":"Review"})
            self.assertEqual(status, 200)
            for stream in (r1,r2):
                self.assertEqual(self.event(stream),data)
        finally:
            r1.close()
            r2.close()
            c1.close()
            c2.close()

    def test_validation(self):
        for invalid in ({"title":""},{"title":"x","status":"bad"},{"title":"x","admin":True},{"title":3},{"title":"a"*121}):
            self.assertEqual(self.api("POST","/api/tasks",invalid)[0],400)
        self.assertEqual(self.api("PATCH","/api/tasks/nope",{"title":"x"})[0],404)
        self.assertEqual(self.api("GET","/api/board")[1]["tasks"],[])

    def test_cross_origin_write_rejected(self):
        status,_=self.api("POST","/api/tasks",{"title":"x"},{"Origin":"https://example.org"})
        self.assertEqual(status,403)

    def test_static_and_health(self):
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=4)
        try:
            conn.request("GET","/")
            response=conn.getresponse()
            self.assertEqual(response.status,200)
            self.assertIn(b"RepoPulse",response.read())
        finally:
            conn.close()
        self.assertEqual(self.api("GET","/health")[1],{"status":"ok"})


if __name__ == "__main__":
    unittest.main()
