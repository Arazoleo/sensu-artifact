"""
Precisão/recall do detector de drift por OCR, com variantes CONTROLADAS da
imagem real de oferta do PPG-CC. Gera mudanças conhecidas (nada / docente
trocado / disciplina adicionada / disciplina removida / horário alterado)
e mede se o detector acusa.

Modos medidos:
  atual     - só linhas "sem casamento" (o que o gerador faz hoje);
  melhorado - atual + entradas curadas AUSENTES do OCR (detecta remoção).

Uso:  /usr/bin/python3 eval/eval_ocr_detector.py   (python do sistema: tem PIL)
"""

import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, ".")
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import gerar_kg_program2 as g  # extractor of program-2  # noqa: E402

BASE_IMG = "/tmp/program-2/horarios.jpg"
DIR_EXP = "/tmp/ocr_exp"
AQUI = os.path.dirname(os.path.abspath(g.__file__))


def caixas_tsv(img_path):
    """Caixas de palavra via tesseract TSV (para localizar alvos de edição)."""
    local = os.path.join(AQUI, ".exp_ocr.jpg")
    saida = os.path.join(AQUI, ".exp_ocr")
    shutil.copy(img_path, local)
    try:
        subprocess.run(["/opt/homebrew/bin/tesseract", local, saida, "-l", "por",
                        "--psm", "6", "tsv"], capture_output=True, timeout=120)
        caixas = []
        with open(saida + ".tsv") as f:
            next(f)
            for ln in f:
                c = ln.rstrip("\n").split("\t")
                if len(c) >= 12 and c[11].strip():
                    caixas.append({"texto": c[11], "x": int(c[6]), "y": int(c[7]),
                                   "w": int(c[8]), "h": int(c[9])})
        return caixas
    finally:
        for p in (local, saida + ".tsv"):
            if os.path.exists(p):
                os.remove(p)


def acha(caixas, alvo):
    for c in caixas:
        if alvo.lower() in c["texto"].lower():
            return c
    return None


def fonte(tam):
    for cam in ("/System/Library/Fonts/Helvetica.ttc",
                "/System/Library/Fonts/Supplemental/Arial.ttf"):
        if os.path.exists(cam):
            try:
                return ImageFont.truetype(cam, tam)
            except OSError:
                continue
    return ImageFont.load_default()


def variante(nome, edita):
    d = os.path.join(DIR_EXP, nome)
    os.makedirs(d, exist_ok=True)
    img = Image.open(BASE_IMG).convert("RGB")
    if edita:
        edita(img)
    img.save(os.path.join(d, "horarios.jpg"), quality=88)
    return d


def rodar_detector(cache_dir, docentes, universo, curados_nomes):
    ocr, avisos = g.extrair_oferta_ocr(cache_dir, docentes, universo)
    sem_casamento = [a for a in avisos if "sem casamento" in a]
    flag_atual = bool(sem_casamento)
    ausentes = [n for n in curados_nomes if n not in ocr]
    flag_melhorado = flag_atual or bool(ausentes)
    return flag_atual, flag_melhorado, len(sem_casamento), len(ausentes)


def main():
    seed = json.load(open(os.path.join(
        AQUI, "src", "programs", "program-2", "kg_seed.json")))
    docentes = seed["secoes"]["docentes"]["itens"]
    curados = [{"nome": o["nome"]} for o in g.OFERTA_2026_2]
    catalogo = curados + [{"nome": d["nome"]}
                          for d in seed["secoes"]["disciplinas"]["itens"]]
    curados_nomes = [o["nome"] for o in g.OFERTA_2026_2]

    # linha de base do detector na imagem intacta (ausencias cronicas do OCR
    # sao descontadas: o "melhorado" compara contra a base, nao contra zero)
    base_dir = variante("v_base", None)
    _, _, sc_base, aus_base = rodar_detector(base_dir, docentes, catalogo,
                                             curados_nomes)
    print(f"base intacta: sem_casamento={sc_base} ausentes_cronicos={aus_base}")

    caixas = caixas_tsv(BASE_IMG)
    alvo_doc = acha(caixas, "[surname-D]") or acha(caixas, "[name-D]")
    alvo_hora = acha(caixas, "19h") or acha(caixas, "14h") or acha(caixas, "19:00")
    alvo_disc = acha(caixas, "Neurais") or acha(caixas, "Software")
    print("alvos:", {k: (v["texto"] if v else None) for k, v in
                     [("doc", alvo_doc), ("hora", alvo_hora), ("disc", alvo_disc)]})

    def pinta(img, c, novo=None, escala=3.4):
        dr = ImageDraw.Draw(img)
        x, y, w, h = c["x"], c["y"], int(c["w"] * (escala if novo else 1.0)), c["h"]
        dr.rectangle([x - 2, y - 2, x + w + 4, y + h + 4], fill="white")
        if novo:
            dr.text((x, y), novo, fill=(40, 40, 60), font=fonte(h + 2))

    variantes = []
    # 3 inalteradas (recompressao realista)
    for q in (92, 75, 60):
        d = os.path.join(DIR_EXP, f"v_intacta_q{q}")
        os.makedirs(d, exist_ok=True)
        Image.open(BASE_IMG).convert("RGB").save(
            os.path.join(d, "horarios.jpg"), quality=q)
        variantes.append((f"intacta_q{q}", False, d))
    # docente trocado
    if alvo_doc:
        d = variante("v_docente", lambda im: pinta(im, alvo_doc, "Fulano de Tal"))
        variantes.append(("docente_trocado", True, d))
    # disciplina adicionada (linha nova no rodape)
    def add_linha(im):
        dr = ImageDraw.Draw(im)
        dr.text((60, im.height - 46),
                "Topicos Especiais em Testes | Prof. Beltrano Qualquer [4] Presencial",
                fill=(40, 40, 60), font=fonte(26))
    d = variante("v_add", add_linha)
    variantes.append(("disciplina_adicionada", True, d))
    # disciplina removida (linha inteira apagada)
    if alvo_disc:
        def remove_linha(im):
            dr = ImageDraw.Draw(im)
            y = alvo_disc["y"]
            dr.rectangle([0, y - 8, im.width, y + alvo_disc["h"] + 10], fill="white")
        d = variante("v_remove", remove_linha)
        variantes.append(("disciplina_removida", True, d))
    # horario alterado
    if alvo_hora:
        d = variante("v_hora", lambda im: pinta(im, alvo_hora, "23h", escala=1.4))
        variantes.append(("horario_alterado", True, d))

    print(f"\n{'variante':22} mudou?  flag_atual  flag_melh.  (novos sc / novas aus.)")
    resultados = []
    for nome, mudou, d in variantes:
        fa, fm, sc, aus = rodar_detector(d, docentes, catalogo, curados_nomes)
        fa_rel = sc > sc_base
        fm_rel = fa_rel or (aus > aus_base)
        resultados.append((nome, mudou, fa_rel, fm_rel))
        print(f"{nome:22} {str(mudou):6} {str(fa_rel):10} {str(fm_rel):10}  "
              f"({sc - sc_base:+d} / {aus - aus_base:+d})")

    for rotulo, idx in (("ATUAL", 2), ("MELHORADO", 3)):
        tp = sum(1 for r in resultados if r[1] and r[idx])
        fn = sum(1 for r in resultados if r[1] and not r[idx])
        fp = sum(1 for r in resultados if not r[1] and r[idx])
        tn = sum(1 for r in resultados if not r[1] and not r[idx])
        prec = tp / (tp + fp) if tp + fp else 1.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        print(f"\n{rotulo}: precisao={prec:.2f} recall={rec:.2f} "
              f"(tp={tp} fp={fp} fn={fn} tn={tn})")


if __name__ == "__main__":
    main()
