"""
Rollout multi-nó REAL: 3 células em containers Docker (um KG por container),
atraso de rede genuíno via tc/netem DENTRO de cada container (egresso), e o
orquestrador no host consumindo o LLM real na nuvem. Mede a resolução por
RPC sob cada atraso e o isolamento sob falha real de container.

Uso:  python3 eval/eval_multinode.py
"""

import json
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, "eval")
from sim_distribuida import humanizar, CONSULTAS  # noqa: E402

DOCKER = "/usr/local/bin/docker"
CELULAS = {"program-1": 8201, "program-2": 8202, "program-4": 8203}


def sh(*args, ok_falhar=False):
    r = subprocess.run(args, capture_output=True, text=True, timeout=600)
    if r.returncode != 0 and not ok_falhar:
        raise RuntimeError(f"{' '.join(args[:4])}: {r.stderr[:300]}")
    return r.stdout.strip()


def chamar(porta, sub, q):
    t0 = time.time()
    req = urllib.request.Request(
        f"https://domain-site/...", method="POST",
        data=json.dumps({"sub": sub, "q": q}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        dados = json.loads(r.read())
    return time.time() - t0, dados


def main():
    print("== build da imagem ==", flush=True)
    sh(DOCKER, "build", "-q", "-f", "Dockerfile.celula", "-t", "sensu-celula", ".")

    print("== subindo 3 células ==", flush=True)
    for prog, porta in CELULAS.items():
        sh(DOCKER, "rm", "-f", f"sensu-cel-{prog}", ok_falhar=True)
        sh(DOCKER, "run", "-d", "--name", f"sensu-cel-{prog}",
           "--cap-add", "NET_ADMIN", "-e", f"PROGRAMA={prog}",
           "-e", "PORTA=8100", "-p", f"{porta}:8100", "sensu-celula")
    time.sleep(4)
    for prog, porta in CELULAS.items():
        with urllib.request.urlopen(f"https://domain-site/...", timeout=10) as r:
            print(f"  {prog}: {r.read().decode()[:60]}")

    try:
        print("\natraso netem | mediana RPC célula | mediana resolução KG | "
              "mediana fim-a-fim (LLM real)", flush=True)
        for delay_ms in (0, 5, 25, 50):
            for prog in CELULAS:
                sh(DOCKER, "exec", f"sensu-cel-{prog}", "tc", "qdisc",
                   "replace", "dev", "eth0", "root", "netem", "delay",
                   f"{delay_ms}ms")
            rpcs, res, tot = [], [], []
            for prog, sub, q in CONSULTAS:
                t0 = time.time()
                t_rpc, dados = chamar(CELULAS[prog], sub, q)
                humanizar(q, dados["bloco"] or "sem dados")
                tot.append(time.time() - t0)
                rpcs.append(t_rpc)
                res.append(dados["t_resolucao_s"])
            print(f"{delay_ms:3d} ms       | {statistics.median(rpcs)*1000:7.1f} ms"
                  f"        | {statistics.median(res)*1000:6.2f} ms          "
                  f"| {statistics.median(tot):5.2f} s", flush=True)

        print("\n== falha real: docker kill na célula program-2 ==", flush=True)
        sh(DOCKER, "kill", "sensu-cel-program-2")
        time.sleep(1)
        ok_o = tot_o = ok_c = tot_c = 0
        for prog, sub, q in CONSULTAS:
            try:
                chamar(CELULAS[prog], sub, q)
                if prog == "program-2":
                    ok_c += 1
                else:
                    ok_o += 1
            except (urllib.error.URLError, ConnectionError, OSError):
                pass
            finally:
                if prog == "program-2":
                    tot_c += 1
                else:
                    tot_o += 1
        print(f"células vivas: {ok_o}/{tot_o} ok | célula morta: {ok_c}/{tot_c} "
              "(falha limpa, isolada)")
    finally:
        for prog in CELULAS:
            sh(DOCKER, "rm", "-f", f"sensu-cel-{prog}", ok_falhar=True)
        print("containers removidos")


if __name__ == "__main__":
    main()
