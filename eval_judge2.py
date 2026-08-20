"""
Segundo juiz independente: deepseek-r1:7b (família DeepSeek, local) - uma
TERCEIRA família de modelo, distinta do respondedor (Gemma) e do primeiro
juiz (gpt-oss). Mesmo prompt e rubrica do eval_judge.py, temperatura 0.
Depois computa a concordância entre os dois juízes por dimensão.

Uso:  python3 eval/eval_judge2.py
"""

import json
import re
import sys
import urllib.request

sys.path.insert(0, "eval")
from eval_judge import PROMPT  # noqa: E402

OLLAMA = "https://domain-site/..."
JUIZ2 = "deepseek-r1:7b"
DIMS = ("correcao", "fundamentacao", "completude", "naturalidade")


def julgar(caso):
    prompt = PROMPT.format(pergunta=caso["pergunta"],
                           fatos=", ".join(caso["fatos"]),
                           resposta=caso["resposta"][:1800])
    corpo = json.dumps({"model": JUIZ2, "stream": False,
                        "messages": [{"role": "user", "content": prompt}],
                        "options": {"temperature": 0.0}}).encode()
    req = urllib.request.Request(OLLAMA, data=corpo,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        bruto = json.loads(r.read()).get("message", {}).get("content", "")
    bruto = re.sub(r"<think>.*?</think>", "", bruto, flags=re.S)
    achados = re.findall(r"\{[^{}]*\}", bruto, re.S)
    for cand in reversed(achados):
        try:
            v = json.loads(cand)
            if all(d in v for d in DIMS):
                return v
        except ValueError:
            continue
    return None


def main():
    dados = json.load(open("eval/resultados_qa_final.json"))
    notas = []
    for i, caso in enumerate(dados["casos"]):
        v = julgar(caso)
        if not v:
            print(f"[{i+1:02d}] juiz2 falhou", flush=True)
            continue
        v["pergunta"] = caso["pergunta"][:70]
        notas.append(v)
        print(f"[{i+1:02d}] C{v['correcao']} F{v['fundamentacao']} "
              f"P{v['completude']} N{v['naturalidade']} {caso['pergunta'][:50]}",
              flush=True)

    n = len(notas)
    ag = {d: sum(x[d] for x in notas) / n for d in DIMS}
    ag["n"] = n
    ag["media_geral"] = sum(ag[d] for d in DIMS) / 4
    print(f"\n== JUIZ 2 ({JUIZ2}) ==")
    for k, v in ag.items():
        print(f"  {k}: {v:.2f}" if isinstance(v, float) else f"  {k}: {v}")
    json.dump({"agregado": ag, "notas": notas},
              open("eval/resultados_judge2.json", "w"),
              ensure_ascii=False, indent=1)

    # concordância com o juiz 1 (pareado por pergunta)
    j1 = json.load(open("eval/resultados_judge.json"))["notas"]
    por_p = {x["pergunta"]: x for x in j1}
    pares = [(por_p[x["pergunta"]], x) for x in notas if x["pergunta"] in por_p]
    print(f"\npares casados: {len(pares)}")
    for d in DIMS:
        a = [p[0][d] for p in pares]
        b = [p[1][d] for p in pares]
        exato = sum(1 for x, y in zip(a, b) if x == y) / len(pares)
        um = sum(1 for x, y in zip(a, b) if abs(x - y) <= 1) / len(pares)
        alto = sum(1 for x, y in zip(a, b) if (x >= 4) == (y >= 4)) / len(pares)
        print(f"  {d:14s}: igual={exato:.2f}  ±1={um:.2f}  concordancia alto/baixo(>=4)={alto:.2f}")


if __name__ == "__main__":
    main()
