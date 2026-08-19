"""
Baseline 2: RAG MONOLÍTICO sobre as MESMAS fontes (os 8 seeds), sem partição
por domínio. Índice único BM25 (puro python) sobre chunks de todas as seções,
top-5 no prompt, mesmo respondedor (gemma4:31b-cloud, temp 0.3). Mede exact/
fact coverage/citação E a precisão de domínio da recuperação - com que
frequência os chunks recuperados vêm do programa errado.

Uso:  python3 eval/baseline_rag_mono.py
"""

import glob
import json
import math
import re
import sys
import time
import unicodedata
import urllib.request
from collections import Counter

sys.path.insert(0, "eval")
from eval_qa import CASOS, MULTI  # noqa: E402

OLLAMA = "https://domain-site/..."
MODELO = "gemma4:31b-cloud"
TOPK = 5


def _norm(s):
    n = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in n if unicodedata.category(c) != "Mn")


def _tokens(s):
    return re.findall(r"[a-z0-9]{2,}", _norm(s))


def _texto(v, prefixo=""):
    """Achata qualquer estrutura JSON em texto plano."""
    if isinstance(v, dict):
        return " ".join(_texto(x, f"{k}: ") for k, x in v.items())
    if isinstance(v, list):
        return " ".join(_texto(x) for x in v)
    return f"{prefixo}{v}" if v is not None else ""


def montar_chunks():
    chunks = []
    for f in sorted(glob.glob("src/programs/*/kg_seed.json")):
        seed = json.load(open(f))
        prog = seed.get("programa", "?")
        for nome_sec, corpo in seed.get("secoes", {}).items():
            fonte = corpo.get("fonte", "") if isinstance(corpo, dict) else ""
            txt = _texto(corpo)
            for i in range(0, len(txt), 800):
                pedaco = txt[i:i + 900]
                if len(pedaco) > 80:
                    chunks.append({"programa": prog, "secao": nome_sec,
                                   "fonte": fonte, "texto": pedaco})
    return chunks


class BM25:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.docs = [(d, _tokens(d["texto"])) for d in docs]
        self.n = len(self.docs)
        self.tam_medio = sum(len(t) for _, t in self.docs) / self.n
        self.df = Counter()
        for _, toks in self.docs:
            for t in set(toks):
                self.df[t] += 1

    def buscar(self, consulta, k):
        qt = _tokens(consulta)
        pontos = []
        for d, toks in self.docs:
            tf = Counter(toks)
            s = 0.0
            for t in qt:
                if t not in tf:
                    continue
                idf = math.log(1 + (self.n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                s += idf * tf[t] * (self.k1 + 1) / (
                    tf[t] + self.k1 * (1 - self.b + self.b * len(toks) / self.tam_medio))
            pontos.append((s, d))
        pontos.sort(key=lambda x: -x[0])
        return [d for s, d in pontos[:k] if s > 0]


def gerar(pergunta, contexto):
    prompt = (
        "Você é um assistente da pós-graduação. Responda usando APENAS o "
        "contexto abaixo. Cite a fonte (URL) da informação usada.\n\n"
        f"CONTEXTO:\n{contexto}\n\nPERGUNTA: {pergunta}")
    corpo = json.dumps({
        "model": MODELO, "stream": False,
        "messages": [{"role": "user", "content": prompt}],
        "options": {"temperature": 0.3},
    }).encode()
    req = urllib.request.Request(OLLAMA, data=corpo,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read()).get("message", {}).get("content", "")


def main():
    chunks = montar_chunks()
    print(f"indice unico: {len(chunks)} chunks de 8 dominios")
    bm = BM25(chunks)
    resultados = []
    casos = [(p, f, prog, "single") for p, f, prog in CASOS] + \
            [(" ".join(t), f, prog, "multi") for t, f, prog in MULTI]
    for i, (pergunta, fatos, prog, tipo) in enumerate(casos):
        top = bm.buscar(pergunta, TOPK)
        ctx = "\n---\n".join(
            f"[fonte: {c['fonte']}]\n{c['texto']}" for c in top)
        try:
            resp = gerar(pergunta, ctx)
        except Exception as e:
            print(f"[{i+1:02d}] ERRO {e}")
            continue
        rn = _norm(resp)
        acertos = [f for f in fatos if _norm(f) in rn]
        dom_ok = None
        dom_prec = None
        if prog:
            dom_prec = (sum(1 for c in top if c["programa"] == prog) / len(top)
                        if top else 0.0)
            dom_ok = bool(top) and top[0]["programa"] == prog
        m = {"tipo": tipo, "pergunta": pergunta, "fatos": fatos,
             "programa_esperado": prog,
             "fact_coverage": len(acertos) / len(fatos),
             "exact_ok": len(acertos) == len(fatos),
             "citation": "http" in rn or "fonte" in rn,
             "dom_top1_ok": dom_ok, "dom_precision": dom_prec,
             "top_dominios": [c["programa"] for c in top],
             "resposta": resp}
        resultados.append(m)
        flag = "✓" if m["exact_ok"] else ("~" if m["fact_coverage"] > 0 else "✗")
        dp = f" domP={dom_prec:.1f}" if dom_prec is not None else ""
        print(f"[{i+1:02d}] {flag} cov={m['fact_coverage']:.2f}{dp} {pergunta[:50]}")

    n = len(resultados)
    com_dom = [r for r in resultados if r["dom_precision"] is not None]
    ag = {"n": n,
          "exact_ok": sum(r["exact_ok"] for r in resultados) / n,
          "fact_coverage": sum(r["fact_coverage"] for r in resultados) / n,
          "citation": sum(r["citation"] for r in resultados) / n,
          "dom_top1_ok": sum(r["dom_top1_ok"] for r in com_dom) / len(com_dom),
          "dom_precision": sum(r["dom_precision"] for r in com_dom) / len(com_dom)}
    print("\n== BASELINE RAG MONOLITICO (BM25 top-5, indice unico) ==")
    for k, v in ag.items():
        print(f"  {k}: {v:.3f}" if isinstance(v, float) else f"  {k}: {v}")
    json.dump({"agregado": ag, "casos": resultados},
              open("eval/resultados_baseline_rag.json", "w"),
              ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
