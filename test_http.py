"""透過 HTTP 測試表單送出、頁面回應與資料保存，不需瀏覽器。"""
import tempfile
import threading
import unittest
from datetime import date
from http.client import HTTPConnection
from http.server import HTTPServer
from pathlib import Path
from urllib.parse import urlencode
from app import Handler
from database import Database


class HTTPTests(unittest.TestCase):
    def test_workflow(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'test.db'
            server = HTTPServer(('127.0.0.1', 0), Handler)
            ready = threading.Event()
            def run():
                server.db = Database(path)
                ready.set()
                try:
                    server.serve_forever()
                finally:
                    server.db.conn.close()
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            self.assertTrue(ready.wait(5))
            client = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            def request(method, route, data=None):
                client.request(method, route, urlencode(data) if data is not None else None,
                               {'Content-Type': 'application/x-www-form-urlencoded'})
                response = client.getresponse()
                return response.status, response.read().decode('utf-8')
            try:
                self.assertEqual(request('GET', '/tasks')[0], 200)
                self.assertEqual(request('POST', '/course', {'name': 'Python'})[0], 303)
                today = date.today().isoformat()
                task = {'id': '', 'course_id': 1, 'name': '期末報告', 'due': today,
                        'importance': 5, 'hours': 3}
                self.assertEqual(request('POST', '/save', task)[0], 303)
                self.assertEqual(request('POST', '/availability', {today: 2})[0], 303)
                self.assertIn('期末報告', request('GET', '/')[1])
                self.assertNotIn('優先分數', request('GET', '/')[1])
                self.assertIn('截止日由早至晚', request('GET', '/')[1])
                self.assertIn('-1 小時', request('GET', '/')[1])
                self.assertIn('今日截止', request('GET', '/')[1])
                self.assertEqual(request('POST', '/availability', {today: 25})[0], 400)
                self.assertIn('-1 小時', request('GET', '/')[1])
                task.update(id=1, name='修改後報告', hours=4)
                self.assertEqual(request('POST', '/save', task)[0], 303)
                self.assertIn('修改後報告', request('GET', '/tasks')[1])
                self.assertEqual(request('POST', '/complete', {'id': 1, 'completed': 1})[0], 303)
                self.assertNotIn('修改後報告', request('GET', '/')[1])
                self.assertEqual(request('POST', '/delete', {'id': 1})[0], 303)
                self.assertNotIn('修改後報告', request('GET', '/tasks')[1])
                task.update(id='', hours=-1)
                self.assertEqual(request('POST', '/save', task)[0], 400)
            finally:
                client.close()
                server.shutdown()
                thread.join(5)
                server.server_close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
