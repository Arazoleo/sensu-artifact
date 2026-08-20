# SENSU evaluation artifact (anonymized for double-blind review)

Companion artifact for the UCC 2026 submission *SENSU: A Federated
Multi-Agent Architecture with Per-Domain Knowledge Graphs for
Auditable Institutional Assistants*.

## Contents

- `eval_qa.py` - the QA harness with the full 48-case suite (40
  single-turn cases and 8 multi-turn conversations) and its gold facts.
  Metrics: exact factual coverage, fact coverage, citation rate, routing
  accuracy, fallback rate, latency.
- `eval_judge.py` - the LLM-as-judge harness. Judge: gpt-oss-120B,
  chat endpoint, temperature 0, four dimensions on a 1-5 scale.
- `judge_prompt_en.txt` - the judge prompt translated to English (the
  original runs in Portuguese, the language of the deployment).
- `results/qa_final_round.json` - final-round per-case metrics and
  aggregates (answer texts removed for anonymity).
- `results/judge_scores.json` - per-case judge scores with
  justifications, plus aggregates.

## Anonymization

Identifiers that could reveal the institution are replaced by stable
placeholders: the eight graduate programs appear as `program-1` ...
`program-8` (numbering consistent with the paper's tables), fields of
study as `[field-N]`, and faculty names in questions and gold facts as
`[surname-X]` / `[advisor-X]`. For this reason the suite is not
runnable against the live deployment from this copy. The methodology,
the metric implementations, the case structure, and all scores are
unmodified. The full runnable system and the de-anonymized suite will
be released publicly upon acceptance.

## Running against your own endpoint

`eval_qa.py` posts each case to a chat API (`API` constant, JSON body
`{"message": ..., "conversation_id": ...}`) and evaluates the JSON
response fields `response`, `program`, `sources`. Point `API` at any
compatible endpoint to reuse the harness. `eval_judge.py` reads the QA
output file and queries the judge model through a local chat endpoint
(`OLLAMA` constant).

## Baselines and probes (added)

- `baseline_llm.py` - the responder alone, no retrieval (parametric floor).
- `baseline_rag_mono.py` - monolithic RAG over the same seeds: single BM25
  index of 438 chunks, top-5, same responder, with domain-precision
  metrics for the retrieval.
- `eval_fallback_adv.py` - 12 out-of-envelope questions plus 10
  adversarial routing cases.
- `results/baseline_llm.json`, `results/baseline_rag_mono.json`,
  `results/fallback_adversarial.json` - per-case metrics and aggregates
  (answer texts removed for anonymity).

- `sim_distribuida.py` - emulated edge-cloud topology: cells as separate
  processes each loading one KG, injected WAN round trips of 0-100 ms,
  and a cell-failure isolation test.

## Ablation, self-maintenance, and distributed probes (added)

- `eval_ablacao_roteamento.py` - routing ablation: deterministic layers
  only, LLM router only, and the production hybrid.
- `eval_ocr_detector.py` - controlled variants of the image-published
  offering measuring the OCR drift detector (v1 name matching and v2
  stored-line reconciliation).
- `baseline_graphrag.py` + `results/baseline_graphrag.json` -
  entity-graph baseline in the spirit of GraphRAG local search.
- `celula_server.py`, `Dockerfile.celula`, `eval_multinode.py` - real
  container rollout: one KG per container, genuine network delay via
  tc netem, and a real cell-failure isolation test.
- `eval_judge2.py` - second independent judge from a third model family
  with inter-judge agreement.
