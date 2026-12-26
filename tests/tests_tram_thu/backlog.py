# Burst of simultaneous connects while the accept loop is briefly starved, as on a busy PC
import socket,threading,time
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
class H(BaseHTTPRequestHandler):
    def do_GET(s): s.send_response(200); s.send_header("Content-Length","0"); s.end_headers()
    def log_message(s,*a): pass
def trial(q):
    class S(ThreadingHTTPServer):
        request_queue_size=q; daemon_threads=True
    s=S(("127.0.0.1",0),H); res=[]
    def c():
        k=socket.socket(); k.settimeout(10)
        try: k.connect(s.server_address); k.sendall(b"GET / HTTP/1.0\r\n\r\n"); res.append(k.recv(15)[9:12])
        except Exception as e: res.append(type(e).__name__)
        finally: k.close()
    ts=[threading.Thread(target=c) for _ in range(30)]; [t.start() for t in ts]
    time.sleep(3); threading.Thread(target=s.serve_forever,daemon=True).start(); [t.join() for t in ts]; s.shutdown(); s.server_close()
    return {str(r):res.count(r) for r in set(res)}
for q in (5,128): print(q,trial(q))
