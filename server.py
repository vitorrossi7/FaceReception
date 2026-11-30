"""Servidor local, sem dependências externas."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import argparse
from urllib.parse import unquote, urlsplit


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(Path(__file__).parent / 'app'), **kwargs)

    def send_head(self):
        path = unquote(urlsplit(self.path).path)
        public_files = {"/", "/index.html", "/style.css", "/app.mjs", "/matcher.mjs"}
        root = Path(self.directory).resolve()
        target = Path(self.translate_path(self.path)).resolve()
        public_assets = any(target.is_relative_to(root / folder) and target.is_file()
                            for folder in ("models", "vendor"))
        if path not in public_files and not public_assets:
            self.send_error(404)
            return None
        return super().send_head()

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        super().end_headers()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    print(f'Abra http://localhost:{args.port}. Para encerrar: Ctrl+C.', flush=True)
    try:
        ThreadingHTTPServer(('127.0.0.1', args.port), Handler).serve_forever()
    except KeyboardInterrupt:
        pass
