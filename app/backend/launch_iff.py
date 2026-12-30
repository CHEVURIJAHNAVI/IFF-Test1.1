import http.client
import socket
import sys
import threading
import time
import webbrowser
import uvicorn

HOST = "127.0.0.1"
CHECK = "--check" in sys.argv

def reserve():
    for port in (8030, 8031, 0):
        sock = socket.socket()
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind((HOST, port))
            return sock
        except OSError as exc:
            sock.close()
            if not port or exc.errno not in (98, 10048, 10013, 48):
                raise
            print(f"Port {port} unavailable. Selecting another port.", flush=True)

def run():
    with reserve() as sock:
        port = sock.getsockname()[1]
        url = f"http://{HOST}:{port}/"
        print(f"Starting IFF at {url}", flush=True)
        server = uvicorn.Server(uvicorn.Config("app.main:app", host=HOST, port=port, use_colors=False))
        verified = threading.Event()

        def monitor():
            while not server.started:
                time.sleep(.2)
            for path, expected in [("/", b"IFF Intelligence"), ("/api/v1/auth/demo-personas", b'"personas"')]:
                conn = http.client.HTTPConnection(HOST, port, timeout=15)
                try:
                    conn.request("GET", path)
                    response = conn.getresponse()
                    if response.status != 200 or expected not in response.read():
                        raise RuntimeError(f"{path} failed verification (HTTP {response.status})")
                except Exception as error:
                    print(f"Startup check failed: {error}", flush=True)
                    server.should_exit = True
                    return
                finally:
                    conn.close()
            verified.set()
            print(f"IFF is ready at {url}", flush=True)
            if CHECK:
                server.should_exit = True
            else:
                webbrowser.open(url)

        threading.Thread(target=monitor, daemon=True).start()
        server.run(sockets=[sock])
        if not verified.is_set():
            sys.exit(1)

if __name__ == "__main__":
    run()
