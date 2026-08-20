"""
Baseline 4: GraphRAG-style (busca local por grafo de entidades) sobre as
MESMAS fontes. Constrói um grafo de entidades (programas, docentes,
disciplinas, linhas de pesquisa) a partir dos 8 seeds, com arestas de
pertencimento e MINISTRA. A recuperação casa entidades citadas na pergunta,
expande a vizinhança de 1 salto e entrega os payloads ao MESMO respondedor.
Sem entidade casada, cai em BM25 sobre os payloads (comportamento de busca
local do GraphRAG). Mede as mesmas métricas dos demais baselines.

Uso:  python3 eval/baseline_graphrag.py
"""

import glob
import json
import re
import sys
import unicodedata

sys.path.insert(0, "eval")
from eval_qa import CASOS, MULTI  # noqa: E402
from baseline_rag_mono import BM25, gerar, _norm, _texto  # noqa: E402

TOP_NOS = 8


def _chave(s):
    n = unicodedata.normalize("NFD", (s or "").lower())
    n = "".join(c for c in n if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", n).strip()


def construir_grafo():
    nos = {}       # id -> {nome, tipo, programa, payload, fonte}
    arestas = {}   # id -> set(ids vizinhos)

    def add_no(nid, nome, tipo, prog, payload, fonte):
        nos[nid] = {"nome": nome, "tipo": tipo, "programa": prog,
                    "payload": payload[:1200], "fonte": fonte}
        arestas.setdefault(nid, set())

    def liga(a, b):
        arestas.setdefault(a, set()).add(b)
        arestas.setdefault(b, set()).add(a)

    for f in sorted(glob.glob("src/programs/*/kg_seed.json")):
        seed = json.load(open(f))
        prog = seed.get("programa", "?")
        s = seed.get("secoes", {})
        fonte_base = seed.get("fonte_base", "")
        # nó do programa carrega a formação (regulamento) e a coordenação
        payload_prog = _texto(s.get("regulamento", {})) + " " + _texto(
            s.get("coordenacao", {}))
        add_no(f"prog:{prog}", seed.get("sigla", prog), "programa", prog,
               payload_prog, fonte_base)
        # docentes
        for d in s.get("docentes", {}).get("itens", []):
            nid = f"doc:{prog}:{_chave(d['nome'])}"
            add_no(nid, d["nome"], "docente", prog, _texto(d),
                   s["docentes"].get("fonte", fonte_base))
            liga(nid, f"prog:{prog}")
        # orientação (contagens por orientador) enriquece o nó do docente
        for o in s.get("orientacao", {}).get("itens", []):
            nid = f"doc:{prog}:{_chave(o.get('orientador', ''))}"
            if nid in nos:
                nos[nid]["payload"] += " " + _texto(o)
        # disciplinas
        for sec_nome in ("disciplinas", "obrigatorias", "eletivas"):
            sec = s.get(sec_nome, {})
            for d in sec.get("itens", []):
                nid = f"disc:{prog}:{_chave(d['nome'])}"
                add_no(nid, d["nome"], "disciplina", prog, _texto(d),
                       sec.get("fonte", fonte_base))
                liga(nid, f"prog:{prog}")
                if d.get("docente"):
                    did = f"doc:{prog}:{_chave(d['docente'])}"
                    if did in nos:
                        liga(nid, did)
        # linhas de pesquisa
        for ln in s.get("docentes", {}).get("linhas_pesquisa", []) or []:
            nid = f"linha:{prog}:{_chave(ln)}"
            add_no(nid, ln, "linha", prog, f"linha de pesquisa: {ln}",
                   s["docentes"].get("fonte", fonte_base))
            liga(nid, f"prog:{prog}")
    return nos, arestas


def casar_entidades(pergunta, nos):
    q = _chave(pergunta)
    achados = []
    for nid, n in nos.items():
        nome = _chave(n["nome"])
        if len(nome) < 5:
            continue
        if nome in q:
            achados.append((len(nome), nid))
            continue
        toks = [t for t in nome.split() if len(t) > 3]
        if len(toks) >= 2 and any(
                f"{toks[i]} {toks[i+1]}" in q for i in range(len(toks) - 1)):
            achados.append((len(nome) // 2, nid))
    achados.sort(reverse=True)
    return [nid for _, nid in achados[:4]]


def main():
    nos, arestas = construir_grafo()
    print(f"grafo: {len(nos)} nós, {sum(len(v) for v in arestas.values())//2} arestas")
    indice = BM25([{"programa": n["programa"], "fonte": n["fonte"],
                    "texto": n["nome"] + " " + n["payload"], "nid": nid}
                   for nid, n in nos.items()])

    resultados = []
    casos = [(p, f, prog, "single") for p, f, prog in CASOS] + \
            [(" ".join(t), f, prog, "multi") for t, f, prog in MULTI]
    for i, (pergunta, fatos, prog, tipo) in enumerate(casos):
        sementes = casar_entidades(pergunta, nos)
        escolhidos = []
        if sementes:
            vistos = []
            for nid in sementes:
                vistos.append(nid)
                vistos.extend(sorted(arestas.get(nid, []))[:4])
            for nid in vistos:
                if nid not in escolhidos:
                    escolhidos.append(nid)
            escolhidos = escolhidos[:TOP_NOS]
            ctx_nos = [nos[nid] for nid in escolhidos]
        else:
            ctx_nos = indice.buscar(pergunta, 5)
        ctx = "\n---\n".join(
            f"[{c.get('tipo', 'nó')} | fonte: {c['fonte']}]\n"
            f"{c.get('nome', '')}: {c.get('payload', c.get('texto', ''))}"
            for c in ctx_nos)
        try:
            resp = gerar(pergunta, ctx)
        except Exception as e:
            print(f"[{i+1:02d}] ERRO {e}")
            continue
        rn = _norm(resp)
        acertos = [x for x in fatos if _norm(x) in rn]
        dom_prec = dom_ok = None
        if prog and ctx_nos:
            dom_prec = sum(1 for c in ctx_nos
                           if c.get("programa") == prog) / len(ctx_nos)
            dom_ok = ctx_nos[0].get("programa") == prog
        m = {"tipo": tipo, "pergunta": pergunta, "fatos": fatos,
             "programa_esperado": prog, "via_entidade": bool(sementes),
             "fact_coverage": len(acertos) / len(fatos),
             "exact_ok": len(acertos) == len(fatos),
             "citation": "http" in rn or "fonte" in rn,
             "dom_top1_ok": dom_ok, "dom_precision": dom_prec,
             "resposta": resp}
        resultados.append(m)
        flag = "✓" if m["exact_ok"] else ("~" if m["fact_coverage"] > 0 else "✗")
        via = "ent" if sementes else "bm25"
        print(f"[{i+1:02d}] {flag} cov={m['fact_coverage']:.2f} via={via} "
              f"{pergunta[:46]}", flush=True)

    n = len(resultados)
    com_dom = [r for r in resultados if r["dom_precision"] is not None]
    ag = {"n": n,
          "exact_ok": sum(r["exact_ok"] for r in resultados) / n,
          "fact_coverage": sum(r["fact_coverage"] for r in resultados) / n,
          "citation": sum(r["citation"] for r in resultados) / n,
          "dom_top1_ok": sum(r["dom_top1_ok"] for r in com_dom) / len(com_dom),
          "dom_precision": sum(r["dom_precision"] for r in com_dom) / len(com_dom),
          "via_entidade": sum(r["via_entidade"] for r in resultados) / n}
    print("\n== BASELINE GRAPHRAG (grafo de entidades, busca local) ==")
    for k, v in ag.items():
        print(f"  {k}: {v:.3f}" if isinstance(v, float) else f"  {k}: {v}")
    json.dump({"agregado": ag, "casos": resultados},
              open("eval/resultados_baseline_graphrag.json", "w"),
              ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
