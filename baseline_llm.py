"""
Baseline 1: LLM SEM recuperação (piso do conhecimento paramétrico).
Mesmas 48 perguntas da suíte, mesmo respondedor (gemma4:31b-cloud, temp 0.3),
nenhum contexto além de um papel mínimo. Mede o que o modelo "sabe" sobre a
instituição sem o substrato de conhecimento do SENSU.

Uso:  python3 eval/baseline_llm.py
"""

import json
import re
import sys
import time
import unicodedata
import urllib.request

sys.path.insert(0, "eval")
from eval_qa import CASOS, MULTI  # noqa: E402

OLLAMA = "https://domain-site/..."
MODELO = "gemma4:31b-cloud"
PAPEL = ("Você é um assistente dos programas de pós-graduação do Instituto de "
         "Ciência e Tecnologia da the-university em [city]. Responda a "
         "pergunta do aluno da melhor forma possível.")


def _norm(s):
    n = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in n if unicodedata.category(c) != "Mn")


def gerar(mensagens):
    corpo = json.dumps({
        "model": MODELO, "stream": False,
        "messages": [{"role": "system", "content": PAPEL}] + mensagens,
        "options": {"temperature": 0.3},
    }).encode()
    req = urllib.request.Request(OLLAMA, data=corpo,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read()).get("message", {}).get("content", "")


def avaliar(resp, fatos):
    rn = _norm(resp)
    acertos = [f for f in fatos if _norm(f) in rn]
    return {
        "fact_coverage": len(acertos) / len(fatos),
        "exact_ok": len(acertos) == len(fatos),
        "citation": ("fonte" in rn and "http" in rn) or "coletado em" in rn,
    }


def main():
    resultados = []
    for i, (pergunta, fatos, prog) in enumerate(CASOS):
        t0 = time.time()
        try:
            resp = gerar([{"role": "user", "content": pergunta}])
        except Exception as e:
            print(f"[{i+1:02d}] ERRO {e}")
            continue
        m = avaliar(resp, fatos)
        m.update({"tipo": "single", "pergunta": pergunta, "fatos": fatos,
                  "resposta": resp, "latencia_s": round(time.time() - t0, 1)})
        resultados.append(m)
        flag = "✓" if m["exact_ok"] else ("~" if m["fact_coverage"] > 0 else "✗")
        print(f"[{i+1:02d}] {flag} cov={m['fact_coverage']:.2f} {pergunta[:55]}")

    for i, (turnos, fatos, prog) in enumerate(MULTI):
        msgs = []
        resp = None
        try:
            for t in turnos:
                msgs.append({"role": "user", "content": t})
                resp = gerar(msgs)
                msgs.append({"role": "assistant", "content": resp})
        except Exception as e:
            print(f"[M{i+1:02d}] ERRO {e}")
            continue
        m = avaliar(resp, fatos)
        m.update({"tipo": "multi", "pergunta": " → ".join(turnos),
                  "fatos": fatos, "resposta": resp})
        resultados.append(m)
        flag = "✓" if m["exact_ok"] else ("~" if m["fact_coverage"] > 0 else "✗")
        print(f"[M{i+1:02d}] {flag} cov={m['fact_coverage']:.2f} {turnos[-1][:50]}")

    n = len(resultados)
    ag = {"n": n,
          "exact_ok": sum(r["exact_ok"] for r in resultados) / n,
          "fact_coverage": sum(r["fact_coverage"] for r in resultados) / n,
          "citation": sum(r["citation"] for r in resultados) / n}
    print("\n== BASELINE LLM-SEM-RECUPERACAO ==")
    for k, v in ag.items():
        print(f"  {k}: {v:.3f}" if isinstance(v, float) else f"  {k}: {v}")
    json.dump({"agregado": ag, "casos": resultados},
              open("eval/resultados_baseline_llm.json", "w"),
              ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
