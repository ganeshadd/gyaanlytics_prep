"""Run on the GPU server: serves nvidia-smi readings as JSON on port 11500. Keep the port on the private network."""
import http.server
import json
import subprocess


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=5, check=True).stdout
            used, memory, total = (x.strip() for x in out.splitlines()[0].split(","))
            status, body = 200, {"utilization": used, "memory_used": memory, "memory_total": total}
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            status, body = 503, {"error": "nvidia-smi unavailable"}
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def log_message(self, *_):
        pass


http.server.ThreadingHTTPServer(("0.0.0.0", 11500), Handler).serve_forever()
