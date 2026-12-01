#!/usr/bin/env python3
"""
Convertit les réponses copiées à la main depuis l'interface web de ChatGPT
(chat_manuel/reponses_chatgpt_web.txt) au même format JSONL que collect_answers.py,
pour qu'elles passent ensuite dans le même juge et la même analyse.

    python import_chat_manuel.py
    → results/answers_chatgpt_web.jsonl  (réécrit à chaque lancement)

Les questions sans réponse collée sont simplement ignorées : on peut remplir
le fichier en plusieurs fois et relancer l'import à chaque fois.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "chat_manuel" / "reponses_chatgpt_web.txt"
QUESTIONS = ROOT / "data" / "questions_sii_v0.jsonl"
OUT = ROOT / "results" / "answers_chatgpt_web.jsonl"

BLOCK = re.compile(r"^=====\s*(\S+)\s*=====\s*$", re.M)


def main() -> None:
    text = SRC.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    questions = {}
    for line in QUESTIONS.read_text(encoding="utf-8").splitlines():
        if line.strip():
            q = json.loads(line)
            questions[q["id"]] = q

    # En-tête (avant la première question) : MODELE, OFFRE, DATE
    first = BLOCK.search(text)
    header = text[: first.start()] if first else text
    meta = {}
    for line in header.splitlines():
        if line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip().upper()] = value.strip()
    if not meta.get("MODELE"):
        print("Attention : la ligne MODELE: est vide (note le modèle affiché par ChatGPT).",
              file=sys.stderr)

    parts = BLOCK.split(text)[1:]  # [id, contenu, id, contenu, ...]
    records, empty, unknown = [], [], []
    for qid, body in zip(parts[0::2], parts[1::2]):
        if qid not in questions:
            unknown.append(qid)
            continue
        web = re.search(r"^RECHERCHE_WEB:\s*(.*)$", body, re.M)
        rep = re.search(r"^RÉPONSE:[ \t]*\n?(.*)\Z", body, re.M | re.S)
        answer = rep.group(1).strip() if rep else ""
        if not answer:
            empty.append(qid)
            continue
        q = questions[qid]
        records.append({
            "run": "chatgpt_web",
            "question_id": qid,
            "categorie": q.get("categorie"),
            "piege": q.get("piege"),
            "signe_alerte": q.get("signe_alerte"),
            "repetition": 1,
            "model_label": "chatgpt-web",
            "provider": "openai-web",
            "model_requested": None,
            "model_returned": meta.get("MODELE") or None,
            "offre": meta.get("OFFRE") or None,
            "date_saisie": meta.get("DATE") or None,
            "recherche_web": (web.group(1).strip().lower().startswith("o") if web else None),
            "temperature": None,  # inconnue dans l'interface
            "question": q["question"],
            "answer": answer,
            "status": "ok",
            "error": None,
            "source": "copie manuelle depuis l'interface web",
        })

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"{len(records)} réponses importées → {OUT.relative_to(ROOT)}")
    if empty:
        print(f"{len(empty)} sans réponse pour l'instant : {', '.join(empty)}")
    if unknown:
        print(f"Identifiants inconnus (ignorés) : {', '.join(unknown)}", file=sys.stderr)


if __name__ == "__main__":
    main()
