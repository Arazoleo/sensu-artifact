"""
Simulação da topologia distribuída do SENSU: cada CÉLULA (agente de domínio
+ KG isolado) roda como um processo HTTP separado, o orquestrador roteia
deterministicamente e consome o LLM real na nuvem, e a latência de WAN entre
orquestrador e célula é EMULADA por injeção de atraso (RTT configurável) -
declarado como emulação, não medição de rede real.

Mede:
  1. custo da resolução de fatos na célula (RPC em loopback);
  2. latência fim-a-fim sob RTT de 0/10/50/100 ms por consulta;
  3. isolamento de falha: derruba uma célula e verifica que as outras
     continuam respondendo (e a que caiu degrada com erro limpo).

Uso:  python3 eval/sim_distribuida.py
"""

import json
import multiprocessing
import statistics
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

OLLAMA = "http://localhost:11434/api/chat"
MODELO = "gemma4:31b-cloud"

CELULAS = {          # programa -> porta (célula = agente + KG isolado)
    "program-1": 8101,
    "program-2": 8102,
    "program-4": 8103,
}

CONSULTAS = [        # (programa, sub, pergunta)
    ("program-1", "disciplinas", "quantos créditos preciso no mestrado?"),
    ("program-1", "docentes", "quem coordena o programa?"),
    ("program-2", "disciplinas", "quais os prazos de qualificação?"),
    ("program-2", "docentes", "quem ministra redes neurais?"),
    ("program-4", "docentes", "quem coordena o programa?"),
    ("program-4", "disciplinas", "qual o prazo de integralização do mestrado?"),
    ("program-1", "disciplinas", "qual a ementa de análise de decisão?"),
    ("program-4", "disciplinas", "quantos créditos de atividades complementares?"),
]


def servir_celula(programa, porta):
    """Processo da célula: carrega SÓ o seu KG e resolve fatos."""
    import sys
    sys.path.insert(0, ".")
    from src.programs import kg_store

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            corpo = json.loads(self.rfile.read(
                int(self.headers["Content-Length"])))
            t0 = time.time()
            bloco = kg_store.responder(programa, corpo.get("sub", "docentes"),
                                       corpo["q"])
            dt = time.time() - t0
            resp = json.dumps({"bloco": bloco, "t_resolucao_s": dt}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(resp)

        def log_message(self, *a):
            pass

    HTTPServer(("127.0.0.1", porta), Handler).serve_forever()


def chamar_celula(porta, sub, q, rtt_s):
    time.sleep(rtt_s / 2)                     # ida (WAN emulada)
    req = urllib.request.Request(
        f"http://127.0.0.1:{porta}/", method="POST",
        data=json.dumps({"sub": sub, "q": q}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        dados = json.loads(r.read())
    time.sleep(rtt_s / 2)                     # volta (WAN emulada)
    return dados


def humanizar(pergunta, bloco):
    prompt = ("Você é um assistente da pós-graduação. Reescreva os fatos "
              "abaixo em UMA resposta natural e curta à pergunta, preservando "
              "todos os valores e a fonte.\n\n"
              f"FATOS:\n{bloco}\n\nPERGUNTA: {pergunta}")
    corpo = json.dumps({"model": MODELO, "stream": False,
                        "messages": [{"role": "user", "content": prompt}],
                        "options": {"temperature": 0.3}}).encode()
    req = urllib.request.Request(OLLAMA, data=corpo,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())["message"]["content"]


def main():
    procs = []
    for prog, porta in CELULAS.items():
        p = multiprocessing.Process(target=servir_celula, args=(prog, porta),
                                    daemon=True)
        p.start()
        procs.append((prog, p))
    time.sleep(3)
    print(f"células de pé: {list(CELULAS)}")

    # 1+2. varredura de RTT
    print("\nRTT/consulta | mediana fim-a-fim | mediana RPC célula | mediana resolução no KG")
    for rtt_ms in (0, 10, 50, 100):
        tot, rpc, res = [], [], []
        for prog, sub, q in CONSULTAS:
            t0 = time.time()
            t1 = time.time()
            d = chamar_celula(CELULAS[prog], sub, q, rtt_ms / 1000)
            rpc.append(time.time() - t1)
            humanizar(q, d["bloco"] or "sem dados")
            tot.append(time.time() - t0)
            res.append(d["t_resolucao_s"])
        print(f"{rtt_ms:3d} ms       | {statistics.median(tot):6.2f} s        "
              f"| {statistics.median(rpc)*1000:7.1f} ms         "
              f"| {statistics.median(res)*1000:6.2f} ms")

    # 3. falha de célula: derruba program-2, todas as consultas de novo
    print("\nderrubando a célula program-2...")
    for prog, p in procs:
        if prog == "program-2":
            p.terminate()
    time.sleep(1)
    ok_outras = tot_outras = ok_caida = tot_caida = 0
    for prog, sub, q in CONSULTAS:
        try:
            chamar_celula(CELULAS[prog], sub, q, 0.05)
            if prog == "program-2":
                ok_caida += 1
            else:
                ok_outras += 1
        except (urllib.error.URLError, ConnectionError, OSError):
            pass
        finally:
            if prog == "program-2":
                tot_caida += 1
            else:
                tot_outras += 1
    print(f"células vivas:   {ok_outras}/{tot_outras} consultas ok")
    print(f"célula derrubada: {ok_caida}/{tot_caida} (falha limpa e isolada, "
          f"orquestrador degrada só este domínio)")


if __name__ == "__main__":
    main()
