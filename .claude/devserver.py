"""Local preview server: static files, correct module types, no caching.

Keeps connections open, accepts many at once, packs text with gzip and answers
range requests, so the page loads the way it will when hosted.
"""
import gzip
import http.server
import os
import re

os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


packed = {}                                     # path: (time of last change, gzipped bytes)


class Handler(http.server.SimpleHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    timeout = 30
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        '.js': 'text/javascript',
        '.mjs': 'text/javascript',
        '.css': 'text/css',
        '.svg': 'image/svg+xml',
        '.woff2': 'font/woff2',
        '.webp': 'image/webp',
        '.mp4': 'video/mp4',
        '.bin': 'application/octet-stream',
        '.json': 'application/json',
    }

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Accept-Ranges', 'bytes')
        super().end_headers()

    def do_GET(self):
        m = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range', ''))
        path = self.translate_path(self.path)
        if not m and path.endswith(('.js', '.mjs', '.css', '.svg', '.json')) and os.path.isfile(path) and 'gzip' in self.headers.get('Accept-Encoding', ''):
            changed = os.path.getmtime(path)
            if packed.get(path, (0,))[0] != changed:
                with open(path, 'rb') as f:
                    packed[path] = (changed, gzip.compress(f.read(), 6))
            body = packed[path][1]
            self.send_response(200)
            self.send_header('Content-Type', self.guess_type(path))
            self.send_header('Content-Encoding', 'gzip')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if not m or not os.path.isfile(path):
            return super().do_GET()
        size = os.path.getsize(path)
        a, b = m.groups()
        if a:
            start, end = int(a), min(int(b), size - 1) if b else size - 1
        else:
            start, end = max(0, size - int(b or 0)), size - 1
        if start > end:
            self.send_response(416)
            self.send_header('Content-Range', f'bytes */{size}')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        self.send_response(206)
        self.send_header('Content-Type', self.guess_type(path))
        self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Content-Length', str(end - start + 1))
        self.end_headers()
        with open(path, 'rb') as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 18, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def log_message(self, fmt, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 256
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass                                    # a browser that hangs up is not news


Server(('127.0.0.1', 5173), Handler).serve_forever()
