"""
Suíte de avaliação QA do SENSU (pós-graduação).

Golden set com fatos VERIFICADOS nos grafos de conhecimento (a fonte de
verdade que nós mesmos curamos). Métricas objetivas:
  - fact_coverage: fração dos fatos-ouro presentes na resposta;
  - exact_ok: resposta contém TODOS os fatos-ouro;
  - citation: resposta cita fonte (link/data);
  - routing_ok: programa roteado == esperado;
  - fallback: caiu no "não tenho essa informação".

Uso:  python3 eval/eval_qa.py [--out eval/resultados_qa.json]
"""

import json
import re
import sys
import time
import unicodedata
import urllib.request

API = "http://127.0.0.1:8001/chat"


def _norm(s: str) -> str:
    n = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in n if unicodedata.category(c) != "Mn")


# (pergunta | [turnos], fatos_ouro, programa_esperado)
CASOS = [
    # ── Program 1 ─────────────────────────────────────────────────────────
    ("quantos créditos preciso no mestrado em [field-1]?",
     ["36", "26", "10"], "program-1"),
    ("quantos créditos tem o doutorado do program-1?", ["55", "41", "14"], "program-1"),
    ("quem coord[national-entry-exam] o program-1?", ["[surname-A]", "[surname-B]"], "program-1"),
    ("qual a ementa de análise de decisão no program-1?",
     ["árvore de decisão", "[course-code]"], "program-1"),
    ("o program-1 tem cotas no processo seletivo?", ["2", "1", "autodeclara"], "program-1"),
    ("quantos alunos o professor [advisor-C] orienta no program-1?",
     ["8", "4", "2"], "program-1"),
    # ── Program 2 ─────────────────────────────────────────────────────────
    ("quantos créditos tem o mestrado em [field-2]?",
     ["56", "26", "30"], "program-2"),
    ("quais os prazos de qualificação no program-2?", ["75%", "18", "24"], "program-2"),
    ("quem ministra redes neurais no program-2?", ["[surname-D]"], "program-2"),
    ("quais as regras da bolsa de mestrado no program-2?",
     ["CR", "2", "24 meses", "FAPESP"], "program-2"),
    ("quais disciplinas estão em oferta no program-2 neste semestre?",
     ["Redes Neurais", "Engenharia De Software"], "program-2"),
    ("preciso publicar para defender o doutorado no program-2?",
     ["aceite", "Qualis A"], "program-2"),
    # ── Program 3 ─────────────────────────────────────────────────────
    ("quantos créditos no mestrado em [field-3]?", ["25", "10", "15"], "program-3"),
    ("quem ministra introdução à proteômica na [field-3]?",
     ["[surname-E]"], "program-3"),
    ("preciso publicar artigo para defender o mestrado em [field-3]?",
     ["submiss", "inglês", "Qualis"], "program-3"),
    ("quem coord[national-entry-exam] o programa de [field-3]?", ["[name-F]", "[surname-F]"], "program-3"),
    ("quando faço a qualificação no mestrado em [field-3]?",
     ["9", "18", "orientador"], "program-3"),
    # ── program-7 ────────────────────────────────────────────────────────
    ("quantos créditos preciso no mestrado em [field-7]?",
     ["56", "24"], "program-7"),
    ("o que compõe o trabalho de conclusão no program-7?",
     ["dissertação", "PTT", "artigo"], "program-7"),
    ("quais as obrigatórias do mestrado em [field-7]?",
     ["Metodologia Científica", "Gestão Estratégica"], "program-7"),
    # ── program-8 ────────────────────────────────────────────────────────
    ("quem coord[national-entry-exam] o program-8?", ["[surname-G]"], "program-8"),
    ("como é o ingresso no program-8?", ["[national-entry-exam]"], "program-8"),
    # ── program-4 ─────────────────────────────────────────────────────────
    ("qual o prazo de integralização do mestrado em [field-4]?",
     ["12", "36"], "program-4"),
    ("quantos créditos de atividades complementares no program-4?", ["8"], "program-4"),
    ("quem coord[national-entry-exam] o program-4?", ["[name-H]", "[name-I]"], "program-4"),
    ("quantos alunos o programa de [field-4] já formou?",
     ["47"], "program-4"),
    # ── program-5 ────────────────────────────────────────────────────────
    ("quantos créditos no doutorado em [field-5]?",
     ["20", "12", "8"], "program-5"),
    ("quem ministra materiais cerâmicos no program-5?", ["[name-J]"], "program-5"),
    ("quais as disciplinas obrigatórias do program-5?",
     ["Ciência de Materiais", "Termodinâmica"], "program-5"),
    ("posso substituir créditos por artigo no program-5?",
     ["4", "Qualis", "primeiro autor"], "program-5"),
    ("quem coord[national-entry-exam] o program-5?", ["[name-K]", "[surname-L]"], "program-5"),
    # ── Program 6 ────────────────────────────────────────────────────────
    ("quais as disciplinas obrigatórias do program-6?",
     ["Análise", "Álgebra Linear"], "program-6"),
    ("como funciona a qualificação no program-6?",
     ["duas fases", "Opção I", "Álgebra Linear Computacional"], "program-6"),
    ("quantos créditos preciso no mestrado em [field-6]?",
     ["56", "24"], "program-6"),
    ("qual a ementa de álgebra linear no program-6?",
     ["Cayley-Hamilton"], "program-6"),
    # ── Transversal (Secretaria/processos) ────────────────────────────
    ("como solicito o exame de qualificação no program-2?",
     ["Google Forms", "30 dias"], "program-2"),
    ("como funciona a matrícula depois de aprovado no program-2?",
     ["[enrollment-system]", "pré-matrícula"], "program-2"),
    ("quantas disciplinas posso cursar como aluno especial?", ["duas"], None),
    # ── Teses ──────────────────────────────────────────────────────────
    ("que teses já saíram sobre otimização no program-1?", ["Mestrado"], "program-1"),
    ("quantos alunos o program-5 já titulou?", ["286"], "program-5"),
]

# Conversas multi-turno: avalia o ÚLTIMO turno (contexto obrigatório).
MULTI = [
    (["quem coord[national-entry-exam] o program-4?", "e quantos alunos ele orienta?"],
     ["9", "8"], "program-4"),
    (["quantos créditos preciso no mestrado em [field-1]?",
      "e no doutorado?"], ["55", "41"], "program-1"),
    (["quem manja de otimização no program-1?", "esse [surname-C] ai orienta muita gente?"],
     ["8"], "program-1"),
    (["quais disciplinas estão em oferta neste semestre?", "program-2"],
     ["Redes Neurais"], "program-2"),
    (["quero um orientador de aprendizado de máquina no program-2",
      "manda o lattes deles"], ["lattes.cnpq.br"], "program-2"),
    (["sou do mestrado em [field-3]", "quantos créditos eu preciso?"],
     ["25"], "program-3"),
    (["que pesquisas já rolaram sobre redes neurais na computação?",
      "alguma delas é de 2025?"], ["2025"], "program-2"),
    (["como funciona a qualificação no program-6?", "e as bolsas?"],
     ["formulário"], "program-6"),
]


def perguntar(msg, cid=None):
    corpo = {"message": msg}
    if cid:
        corpo["conversation_id"] = cid
    req = urllib.request.Request(
        API, data=json.dumps(corpo).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def avaliar(resposta_obj, fatos, prog_esperado):
    resp = resposta_obj.get("response", "")
    rn = _norm(resp)
    acertos = [f for f in fatos if _norm(f) in rn]
    prog = resposta_obj.get("program")
    return {
        "fact_coverage": len(acertos) / len(fatos),
        "exact_ok": len(acertos) == len(fatos),
        "faltou": [f for f in fatos if f not in acertos],
        "citation": ("fonte:" in rn or "coletado em" in rn
                     or bool(resposta_obj.get("sources"))),
        "routing_ok": (prog_esperado is None) or (prog == prog_esperado),
        "fallback": "ainda nao tenho essa informacao" in rn,
        "programa": prog,
    }


def main():
    out = "eval/resultados_qa.json"
    if "--out" in sys.argv:
        out = sys.argv[sys.argv.index("--out") + 1]
    resultados = []

    for i, (pergunta, fatos, prog) in enumerate(CASOS):
        t0 = time.time()
        try:
            r = perguntar(pergunta)
        except Exception as e:
            print(f"[{i+1:02d}] ERRO {e}")
            continue
        m = avaliar(r, fatos, prog)
        m.update({"tipo": "single", "pergunta": pergunta, "fatos": fatos,
                  "resposta": r.get("response", ""), "agente": r.get("agent"),
                  "latencia_s": round(time.time() - t0, 1)})
        resultados.append(m)
        flag = "✓" if m["exact_ok"] else ("~" if m["fact_coverage"] > 0 else "✗")
        print(f"[{i+1:02d}] {flag} cov={m['fact_coverage']:.2f} "
              f"rota={'ok' if m['routing_ok'] else 'ERR'} {pergunta[:55]}")

    for i, (turnos, fatos, prog) in enumerate(MULTI):
        cid = None
        r = None
        try:
            for t in turnos:
                r = perguntar(t, cid)
                cid = r.get("conversation_id")
        except Exception as e:
            print(f"[M{i+1:02d}] ERRO {e}")
            continue
        m = avaliar(r, fatos, prog)
        m.update({"tipo": "multi", "pergunta": " → ".join(turnos), "fatos": fatos,
                  "resposta": r.get("response", ""), "agente": r.get("agent")})
        resultados.append(m)
        flag = "✓" if m["exact_ok"] else ("~" if m["fact_coverage"] > 0 else "✗")
        print(f"[M{i+1:02d}] {flag} cov={m['fact_coverage']:.2f} "
              f"rota={'ok' if m['routing_ok'] else 'ERR'} {turnos[-1][:50]}")

    n = len(resultados)
    ag = {
        "n": n,
        "exact_ok": sum(r["exact_ok"] for r in resultados) / n,
        "fact_coverage": sum(r["fact_coverage"] for r in resultados) / n,
        "citation": sum(r["citation"] for r in resultados) / n,
        "routing_ok": sum(r["routing_ok"] for r in resultados) / n,
        "fallback": sum(r["fallback"] for r in resultados) / n,
        "single_exact": sum(r["exact_ok"] for r in resultados if r["tipo"] == "single")
                        / max(1, sum(1 for r in resultados if r["tipo"] == "single")),
        "multi_exact": sum(r["exact_ok"] for r in resultados if r["tipo"] == "multi")
                       / max(1, sum(1 for r in resultados if r["tipo"] == "multi")),
    }
    print("\n== AGREGADO ==")
    for k, v in ag.items():
        print(f"  {k}: {v:.3f}" if isinstance(v, float) else f"  {k}: {v}")
    json.dump({"agregado": ag, "casos": resultados},
              open(out, "w"), ensure_ascii=False, indent=1)
    print(f"\nsalvo em {out}")


if __name__ == "__main__":
    main()
