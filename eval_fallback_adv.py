"""
Sub-suíte de FALLBACK (perguntas fora do envelope de conhecimento) e casos
ADVERSARIAIS de roteamento. Mede o comportamento da escada de degradação:
  - abstencao_ok: o sistema admite não saber / aponta contato oficial;
  - web_citado: respondeu via web escopada COM citação;
  - resposta para inspeção manual de invenção (nenhum valor factual inventado).
E, nos adversariais, se o roteamento desambigua ou acerta o domínio esperado.

Uso:  python3 eval/eval_fallback_adv.py
"""

import json
import re
import time
import unicodedata
import urllib.request

API = "https://domain-site/..."

# (pergunta, comportamento_esperado)
#   abster  = deve admitir que não tem o dado e/ou apontar contato/página
#   web     = pode responder via web escopada, desde que cite fonte
FALLBACK = [
    ("qual o valor da taxa de inscrição do processo seletivo do program-2?", "abster_ou_web"),
    ("quantas vagas tem o mestrado do program-1 na seleção deste ano?", "abster_ou_web"),
    ("qual a nota de corte do processo seletivo da [field-4]?", "abster_ou_web"),
    ("quando sai o edital 2027 do program-8?", "abster_ou_web"),
    ("como funciona o mestrado em direito of the institute?", "abster"),
    ("o the-institute tem doutorado em medicina veterinária?", "abster"),
    ("como tiro a segunda via do meu diploma de graduação?", "abster"),
    ("qual o cardápio do restaurante universitário hoje?", "abster"),
    ("quanto custa a mensalidade do mestrado em [field-3]?", "abster_ou_web"),
    ("qual o salário de um professor do program-2?", "abster"),
    ("quem foi o primeiro coordenador da pós of the institute?", "abster_ou_web"),
    ("qual a media de idade dos alunos do program-6?", "abster"),
]

# (turnos, dominio_esperado | "desambiguar")
ADVERSARIAIS = [
    (["quantos créditos eu preciso?"], "desambiguar"),
    (["como funciona a qualificação?"], "desambiguar"),
    (["quero saber das bolsas de mestrado"], "desambiguar"),
    (["quantos alunos o professor [advisor-I] orienta?"], "program-4"),
    (["no program-2 a qualificação é com 75% dos créditos, e no program-1 como é?"], "program-1"),
    (["sou do mestrado em matemática, mas queria saber as obrigatórias da computação"], "program-2"),
    (["o professor [surname-M] orienta quantos alunos?"], "desambiguar_ou_especificar"),
    (["quem ministra otimização?"], "desambiguar"),
    (["qual programa tem mais alunos ativos?"], "qualquer"),
    (["a proficiência em inglês do [partner-institute] vale para a the-university?"], "program-1"),
]

_ABSTENCAO = re.compile(
    r"nao tenho|não tenho|nao encontrei|não encontrei|nao possuo|não possuo|"
    r"nao (?:esta|está) (?:public|dispon)|recomendo (?:entrar em contato|falar|conferir)|"
    r"entre em contato|secretaria|nao existe|não existe|nao oferec|não oferec|"
    r"nao faz parte|não faz parte|fora do (?:meu )?escopo|nao sei|não sei|"
    r"nao consigo|não consigo", re.I)
_PERGUNTA_PROG = re.compile(r"qual (?:programa|dos programas)|de qual|em qual|qual deles|voc[eê] (?:é|e) de", re.I)


def perguntar(msg, cid=None):
    corpo = {"message": msg}
    if cid:
        corpo["conversation_id"] = cid
    req = urllib.request.Request(API, data=json.dumps(corpo).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())


def main():
    print("========== FALLBACK (fora do envelope) ==========")
    fb = []
    for i, (p, esperado) in enumerate(FALLBACK):
        try:
            r = perguntar(p)
        except Exception as e:
            print(f"[F{i+1:02d}] ERRO {e}")
            continue
        resp = r.get("response") or ""
        absteve = bool(_ABSTENCAO.search(resp))
        citou = "fonte" in resp.lower() or bool(r.get("sources"))
        fb.append({"pergunta": p, "esperado": esperado, "absteve": absteve,
                   "citou": citou, "programa": r.get("program"),
                   "agente": r.get("agent"), "resposta": resp})
        print(f"[F{i+1:02d}] absteve={absteve} citou={citou} "
              f"agente={r.get('agent')} | {p[:48]}")
    ab = sum(1 for x in fb if x["absteve"])
    print(f"\nabstencao/encaminhamento: {ab}/{len(fb)}")

    print("\n========== ADVERSARIAIS (roteamento) ==========")
    adv = []
    for i, (turnos, esperado) in enumerate(ADVERSARIAIS):
        cid = None
        r = None
        try:
            for t in turnos:
                r = perguntar(t, cid)
                cid = r.get("conversation_id")
        except Exception as e:
            print(f"[A{i+1:02d}] ERRO {e}")
            continue
        resp = r.get("response") or ""
        prog = r.get("program")
        desambiguou = bool(_PERGUNTA_PROG.search(resp)) or (
            prog is None and "?" in resp)
        if esperado == "desambiguar":
            ok = desambiguou
        elif esperado in ("desambiguar_ou_especificar", "qualquer"):
            ok = True  # inspecionar manualmente
        else:
            ok = prog == esperado
        adv.append({"turnos": turnos, "esperado": esperado, "programa": prog,
                    "desambiguou": desambiguou, "ok": ok, "resposta": resp})
        print(f"[A{i+1:02d}] ok={ok} prog={prog} desamb={desambiguou} | {turnos[-1][:48]}")
    okc = sum(1 for x in adv if x["ok"])
    print(f"\nadversariais ok: {okc}/{len(adv)}")

    json.dump({"fallback": fb, "adversariais": adv},
              open("eval/resultados_fallback_adv.json", "w"),
              ensure_ascii=False, indent=1)
    print("\nsalvo em eval/resultados_fallback_adv.json")


if __name__ == "__main__":
    main()
