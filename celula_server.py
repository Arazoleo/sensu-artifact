"""
Servidor de CÉLULA do SENSU para o rollout multi-nó: um container = um
domínio = um KG isolado. Expõe a resolução determinística de fatos via HTTP.
Configuração por ambiente: PROGRAMA (id do domínio) e PORTA.
"""

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from src.programs import kg_store  # noqa: E402

PROGRAMA = os.environ.get("PROGRAMA", "program-1")
PORTA = int(os.environ.get("PORTA", "8100"))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"status":"ok","programa":"' + PROGRAMA.encode() + b'"}')

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        t0 = time.time()
        bloco = kg_store.responder(PROGRAMA, corpo.get("sub", "docentes"),
                                   corpo["q"])
        dt = time.time() - t0
        resp = json.dumps({"bloco": bloco, "t_resolucao_s": dt}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(resp)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"celula {PROGRAMA} na porta {PORTA}", flush=True)
    HTTPServer(("0.0.0.0", PORTA), Handler).serve_forever()
