import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from aa_voice.audio import Cache, Config, AudioError
from test_audio import wav_bytes


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.requests.append((self.path, json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
        self.send_response(self.server.status)
        self.send_header('Content-Type', self.server.media_type)
        self.end_headers()
        self.wfile.write(wav_bytes())

    def log_message(self, *args):
        pass


class HTTPTests(unittest.TestCase):
    def test_http_and_offline_cache(self):
        with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            server.requests = []
            server.status = 200
            server.media_type = 'audio/wav'
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.addCleanup(thread.join, 2)
            cfg = Config(Path(tmp), url=f'http://127.0.0.1:{server.server_port}/v1/audio/speech')
            try:
                self.assertFalse(Cache(cfg).get('test')[1])
                self.assertEqual(server.requests[0][0], '/v1/audio/speech')
                self.assertEqual(server.requests[0][1]['input'], 'test')
                server.media_type = 'text/html'
                with self.assertRaises(AudioError): Cache(cfg).get('invalid media')
                server.status = 503
                with self.assertRaises(AudioError): Cache(cfg).get('offline')
            finally:
                server.shutdown()
            self.assertTrue(Cache(cfg).get('test')[1])
            self.assertEqual(len(list(Path(tmp).rglob('*.wav'))), 1)
