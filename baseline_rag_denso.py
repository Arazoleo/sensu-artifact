"""
Baseline 2b: RAG MONOLÍTICO DENSO sobre as mesmas fontes. Mesmo índice de
chunks do baseline BM25 (438 chunks, 800 chars com 100 de sobreposição, sem
partição por domínio), mas recuperação por embedding multilíngue
(embeddinggemma via Ollama) e similaridade de cosseno, top-5, mesmo
respondedor. Responde à objeção "BM25 é espantalho para a crítica a
embeddings".

Uso:  python3 eval/baseline_rag_denso.py
"""

import json
import math
import sys
import time
import unicodedata
import urllib.request

sys.path.insert(0, "eval")
from eval_qa import CASOS, MULTI  # noqa: E402
from baseline_rag_mono import montar_chunks, gerar, _norm  # noqa: E402

OLLAMA_EMB = "https://domain-site/..."
MODELO_EMB = "embeddinggemma:latest"
TOPK = 5


def embutir(textos):
    corpo = json.dumps({"model": MODELO_EMB, "input": textos}).encode()
    req = urllib.request.Request(OLLAMA_EMB, data=corpo,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())["embeddings"]


def cos(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    return dot / (na * nb) if na and nb else 0.0


def main():
    chunks = montar_chunks()
    print(f"indice denso: {len(chunks)} chunks | embedding: {MODELO_EMB}")
    vetores = []
    for i in range(0, len(chunks), 32):
        vetores.extend(embutir([c["texto"] for c in chunks[i:i + 32]]))
        print(f"  embutidos {min(i+32, len(chunks))}/{len(chunks)}", flush=True)

    resultados = []
    casos = [(p, f, prog, "single") for p, f, prog in CASOS] + \
            [(" ".join(t), f, prog, "multi") for t, f, prog in MULTI]
    for i, (pergunta, fatos, prog, tipo) in enumerate(casos):
        qv = embutir([pergunta])[0]
        pontuados = sorted(((cos(qv, v), c) for v, c in zip(vetores, chunks)),
                           key=lambda x: -x[0])[:TOPK]
        top = [c for s, c in pontuados]
        ctx = "\n---\n".join(f"[fonte: {c['fonte']}]\n{c['texto']}" for c in top)
        try:
            resp = gerar(pergunta, ctx)
        except Exception as e:
            print(f"[{i+1:02d}] ERRO {e}")
            continue
        rn = _norm(resp)
        acertos = [f for f in fatos if _norm(f) in rn]
        dom_prec = dom_ok = None
        if prog:
            dom_prec = sum(1 for c in top if c["programa"] == prog) / len(top)
            dom_ok = top[0]["programa"] == prog
        m = {"tipo": tipo, "pergunta": pergunta, "fatos": fatos,
             "programa_esperado": prog,
             "fact_coverage": len(acertos) / len(fatos),
             "exact_ok": len(acertos) == len(fatos),
             "citation": "http" in rn or "fonte" in rn,
             "dom_top1_ok": dom_ok, "dom_precision": dom_prec,
             "resposta": resp}
        resultados.append(m)
        flag = "✓" if m["exact_ok"] else ("~" if m["fact_coverage"] > 0 else "✗")
        dp = f" domP={dom_prec:.1f}" if dom_prec is not None else ""
        print(f"[{i+1:02d}] {flag} cov={m['fact_coverage']:.2f}{dp} {pergunta[:50]}",
              flush=True)

    n = len(resultados)
    com_dom = [r for r in resultados if r["dom_precision"] is not None]
    ag = {"n": n,
          "exact_ok": sum(r["exact_ok"] for r in resultados) / n,
          "fact_coverage": sum(r["fact_coverage"] for r in resultados) / n,
          "citation": sum(r["citation"] for r in resultados) / n,
          "dom_top1_ok": sum(r["dom_top1_ok"] for r in com_dom) / len(com_dom),
          "dom_precision": sum(r["dom_precision"] for r in com_dom) / len(com_dom)}
    print("\n== BASELINE RAG MONOLITICO DENSO (embeddinggemma top-5) ==")
    for k, v in ag.items():
        print(f"  {k}: {v:.3f}" if isinstance(v, float) else f"  {k}: {v}")
    json.dump({"agregado": ag, "casos": resultados},
              open("eval/resultados_baseline_rag_denso.json", "w"),
              ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
