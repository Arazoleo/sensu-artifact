"""
LLM-as-Judge do SENSU: julga as respostas cole[surname-F]s pelo eval_qa.py
com um modelo DIFERENTE do que responde (juiz: gpt-oss:120b-cloud vs
respondedor: gemma-family 31B), em 4 dimensões (1-5):

  - correcao     : os fatos batem com o gabarito?
  - fundamentacao: cita fonte/data e não inventa além dos fatos?
  - completude   : responde tudo que foi perguntado?
  - naturalidade : soa como um atendente humano, claro e bem organizado?

Uso:  python3 eval/eval_judge.py [--in eval/resultados_qa_final.json]
"""

import json
import re
import sys
import urllib.request

OLLAMA = "http://localhost:11434/api/chat"
JUIZ = "gpt-oss:120b-cloud"

PROMPT = """Você é um avaliador rigoroso de assistentes acadêmicos.

PERGUNTA DO ALUNO:
{pergunta}

FATOS-OURO (verificados nas fontes oficiais - a resposta correta DEVE contê-los):
{fatos}

RESPOSTA DO ASSISTENTE:
{resposta}

Avalie a resposta em 4 dimensões, cada uma de 1 (péssimo) a 5 (excelente):
- correcao: os fatos apresentados batem com os fatos-ouro? (5 = todos corretos e presentes; 1 = errados ou ausentes)
- fundamentacao: cita fonte oficial com data? Evita afirmar coisas além dos fatos?
- completude: responde integralmente o que foi perguntado?
- naturalidade: clara, bem organizada, tom adequado de atendimento?

Responda AP[national-entry-exam]S com JSON válido:
{{"correcao": n, "fundamentacao": n, "completude": n, "naturalidade": n, "justificativa": "1 frase"}}"""


def julgar(caso):
    prompt = PROMPT.format(
        pergunta=caso["pergunta"],
        fatos=", ".join(caso["fatos"]),
        resposta=caso["resposta"][:1800],
    )
    corpo = json.dumps({
        "model": JUIZ, "stream": False,
        "messages": [{"role": "user", "content": prompt}],
        "options": {"temperature": 0.0},
    }).encode()
    req = urllib.request.Request(OLLAMA, data=corpo,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        bruto = json.loads(r.read()).get("message", {}).get("content", "")
    m = re.search(r"\{.*\}", bruto, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


def main():
    entrada = "eval/resultados_qa_final.json"
    if "--in" in sys.argv:
        entrada = sys.argv[sys.argv.index("--in") + 1]
    dados = json.load(open(entrada))
    casos = dados["casos"]
    notas = []
    for i, caso in enumerate(casos):
        v = julgar(caso)
        if not v:
            print(f"[{i+1:02d}] juiz falhou")
            continue
        v["pergunta"] = caso["pergunta"][:70]
        v["tipo"] = caso["tipo"]
        notas.append(v)
        print(f"[{i+1:02d}] C{v['correcao']} F{v['fundamentacao']} "
              f"P{v['completude']} N{v['naturalidade']} {caso['pergunta'][:52]}")

    n = len(notas)
    ag = {dim: sum(x[dim] for x in notas) / n
          for dim in ("correcao", "fundamentacao", "completude", "naturalidade")}
    ag["n"] = n
    ag["media_geral"] = sum(ag[d] for d in
                            ("correcao", "fundamentacao", "completude", "naturalidade")) / 4
    print(f"\n== JUIZ ({JUIZ}, escala 1-5) ==")
    for k, v in ag.items():
        print(f"  {k}: {v:.2f}" if isinstance(v, float) else f"  {k}: {v}")
    json.dump({"agregado": ag, "notas": notas},
              open("eval/resultados_judge.json", "w"), ensure_ascii=False, indent=1)
    print("\nsalvo em eval/resultados_judge.json")


if __name__ == "__main__":
    main()
