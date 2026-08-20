"""
Ablação do roteamento nas 40 perguntas single-turn da suíte:

  det   - só as camadas determinísticas (keywords do prior + lookup de
          docente no KG + gatilho da secretaria); sem LLM.
  llm   - só o roteador LLM, sem prior nenhum (sticky e histórico vazios).
  hib   - a ordem de produção (secretaria -> prior -> docente -> LLM).

Métrica: acurácia de domínio (== programa esperado; o caso transversal da
secretaria conta como acerto quando cai na secretaria). Multi-turn fica de
fora porque depende do estado de sessão, o que a ablação removeria de
qualquer forma.

Uso:  ./.venv/bin/python eval/eval_ablacao_roteamento.py
"""

import sys

sys.path.insert(0, ".")
sys.path.insert(0, "eval")

from eval_qa import CASOS  # noqa: E402
from src.programs import match_program, PROGRAMS  # noqa: E402
from src.programs import kg_store  # noqa: E402
from src.agents import llm_router  # noqa: E402
from src.agents.central_router import _SECRETARIA_KW, _norm  # noqa: E402

IDS = [p["id"] for p in PROGRAMS]


def rota_det(pergunta):
    q = _norm(pergunta)
    if any(k in q for k in _SECRETARIA_KW) and not match_program(pergunta):
        return "secretaria"
    prog = match_program(pergunta)
    if prog:
        return prog["id"]
    return kg_store.find_program_by_docente(pergunta, IDS)


def rota_llm(pergunta):
    rota = llm_router.route(pergunta, PROGRAMS, sticky=None, historico="")
    if not rota:
        return None
    if rota.get("programa"):
        return rota["programa"]
    cands = rota.get("candidatos") or []
    return ("desambiguacao", cands) if len(cands) >= 2 else (
        cands[0] if cands else None)


def rota_hib(pergunta):
    d = rota_det(pergunta)
    if d:
        return d
    return rota_llm(pergunta)


def certo(saida, esperado):
    if esperado is None:                       # caso transversal da secretaria
        return saida == "secretaria"
    if isinstance(saida, tuple):               # pediu desambiguação
        return False
    return saida == esperado


def main():
    placar = {"det": 0, "llm": 0, "hib": 0}
    sem_rota = {"det": 0, "llm": 0, "hib": 0}
    desamb = {"det": 0, "llm": 0, "hib": 0}
    for i, (perg, _, esperado) in enumerate(CASOS):
        for modo, fn in (("det", rota_det), ("llm", rota_llm), ("hib", rota_hib)):
            try:
                saida = fn(perg)
            except Exception as e:
                print(f"[{i+1:02d}] {modo} ERRO {e}")
                saida = None
            if saida is None:
                sem_rota[modo] += 1
            if isinstance(saida, tuple):
                desamb[modo] += 1
            if certo(saida, esperado):
                placar[modo] += 1
        print(f"[{i+1:02d}] det={rota_det(perg)} | esperado={esperado} | {perg[:44]}",
              flush=True)

    n = len(CASOS)
    print(f"\n== ABLACAO ({n} single-turn) ==")
    for modo, nome in (("det", "só determinístico"), ("llm", "só roteador LLM"),
                       ("hib", "híbrido (produção)")):
        print(f"  {nome:22s}: {placar[modo]}/{n} = {placar[modo]/n:.3f} "
              f"(sem rota: {sem_rota[modo]}, pediria desambiguação: {desamb[modo]})")


if __name__ == "__main__":
    main()
