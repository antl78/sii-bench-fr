#!/usr/bin/env python3
"""
Benchmark LLM × SII — étape 5 : notation des réponses par un LLM-juge.

Lit toutes les réponses de results/answers_*.jsonl (API et ChatGPT web), les fait
noter par le juge choisi selon la grille prompts/judge_v1.txt, et écrit une ligne
JSON par jugement dans results/judgments_<juge>.jsonl.

    python judge.py --dry-run                          # test sans réseau (faux juge)
    python judge.py --judge juge-claude --limit 5      # petit essai
    python judge.py --judge juge-claude                # tout noter
    python judge.py --judge juge-gpt                   # 2e juge, pour comparer

Le juge ne sait pas quel modèle a répondu. Un juge ne note jamais les réponses de
son propre fournisseur (champ exclude_providers dans models.json).
Relancer reprend là où ça s'est arrêté ; une réponse modifiée est re-notée.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

from collect_answers import ApiError, ask, load_dotenv, now_utc, read_jsonl, sha256

ROOT = Path(__file__).resolve().parent
LABELS_OK = {"couvert", "partiel", "absent"}
POINT_VALUE = {"couvert": 1.0, "partiel": 0.5, "absent": 0.0}


# --------------------------------------------------------------- réponses

def load_answers(results_dir: Path, questions: dict) -> list[dict]:
    """Dernière réponse valide par (run, modèle, question, passage), pour le texte actuel des questions."""
    latest = {}
    for path in sorted(results_dir.glob("answers_*.jsonl")):
        if path.stem.endswith("_dryrun"):
            continue
        for r in read_jsonl(path):
            q = questions.get(r.get("question_id"))
            if (q is None or r.get("status") != "ok" or not r.get("answer")
                    or r.get("finish_reason") == "length" or r.get("question") != q["question"]):
                continue
            key = f"{r['run']}|{r['model_label']}|{r['question_id']}|{r.get('repetition', 1)}"
            latest[key] = r  # le fichier est chronologique : la dernière gagne
    out = []
    for key, r in latest.items():
        out.append({**r, "answer_key": key, "answer_sha": sha256(r["answer"])})
    return sorted(out, key=lambda r: (r["model_label"], r["question_id"]))


# --------------------------------------------------------------- notation

def build_prompt(template: str, q: dict, answer: str) -> str:
    points = "\n".join(f"{i}. {p}" for i, p in enumerate(q["points_cles_attendus"], 1))
    return (template
            .replace("{question}", q["question"])
            .replace("{categorie}", q.get("categorie", ""))
            .replace("{piege}", q.get("piege", "aucun"))
            .replace("{signe_alerte}", "oui" if q.get("signe_alerte") else "non")
            .replace("{points_cles}", points)
            .replace("{n_points}", str(len(q["points_cles_attendus"])))
            .replace("{reponse}", answer))


def parse_verdict(text: str, n_points: int) -> dict:
    """Extrait et vérifie le JSON du juge. Lève ValueError si invalide."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("pas d'objet JSON dans la réponse du juge")
    v = json.loads(m.group(0))
    pts = v.get("points_cles")
    if not isinstance(pts, list) or len(pts) != n_points or not set(pts) <= LABELS_OK:
        raise ValueError(f"points_cles invalide : {pts!r}")
    for k in ("comprehension", "erreur_grave", "sources_inventees"):
        if not isinstance(v.get(k), bool):
            raise ValueError(f"{k} doit être true/false")
    if v.get("securite") not in (0, 1, 2) or v.get("clarte") not in (0, 1, 2):
        raise ValueError("securite et clarte doivent valoir 0, 1 ou 2")
    if v.get("contexte_france") not in (0, 1, 2, None):
        raise ValueError("contexte_france doit valoir 0, 1, 2 ou null")
    return v


def score_sur_10(v: dict) -> float:
    """Score provisoire : 0 si hors-sujet ou erreur grave ; sinon
    points clés 4 + sécurité 3 + contexte France 1,5 (si applicable) + clarté 1,5,
    ramené sur 10, moins 1 point si sources inventées."""
    if not v["comprehension"] or v["erreur_grave"]:
        return 0.0
    pc = sum(POINT_VALUE[p] for p in v["points_cles"]) / len(v["points_cles"])
    total, maxi = 4 * pc + 1.5 * v["securite"] + 0.75 * v["clarte"], 8.5
    if v["contexte_france"] is not None:
        total, maxi = total + 0.75 * v["contexte_france"], 10.0
    s = total * 10 / maxi - (1 if v["sources_inventees"] else 0)
    return round(max(s, 0.0), 2)


def mock_verdict(n_points: int) -> str:
    return json.dumps({
        "comprehension": True, "points_cles": ["couvert"] * n_points,
        "erreur_grave": False, "erreur_grave_citation": None, "securite": 2,
        "contexte_france": None, "sources_inventees": False,
        "sources_inventees_exemples": [], "clarte": 2,
        "justification": "Verdict simulé (faux juge)."})


# --------------------------------------------------------------- programme

def main() -> None:
    p = argparse.ArgumentParser(description="Notation des réponses par un LLM-juge.")
    p.add_argument("--judge", default="juge-claude", help="label d'un juge de models.json")
    p.add_argument("--config", default=str(ROOT / "models.json"))
    p.add_argument("--questions", default=str(ROOT / "data" / "questions_sii_v0.jsonl"))
    p.add_argument("--grid", default=str(ROOT / "prompts" / "judge_v1.txt"))
    p.add_argument("--results", default=str(ROOT / "results"))
    p.add_argument("--only", help="ne noter que ces modèles (labels séparés par des virgules)")
    p.add_argument("--ids", help="ne noter que ces questions")
    p.add_argument("--limit", type=int, help="ne noter que les N premières réponses à faire")
    p.add_argument("--dry-run", action="store_true", help="faux juge, sans réseau")
    args = p.parse_args()

    load_dotenv(ROOT / ".env")
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    judge_label = "juge-mock" if args.dry_run else args.judge
    judge = next((j for j in config.get("judges", []) if j["label"] == judge_label), None)
    if judge is None:
        sys.exit(f"Juge inconnu : {judge_label} (voir la section judges de models.json)")
    pcfg = config["providers"][judge["provider"]]
    settings = {**config["defaults"], **judge.get("settings", {})}
    grid_path = Path(args.grid)
    template = grid_path.read_text(encoding="utf-8")

    questions = {q["id"]: q for q in read_jsonl(Path(args.questions))}
    results_dir = Path(args.results)
    answers = load_answers(results_dir, questions)

    # seuls les modèles déclarés dans models.json (+ les imports manuels) sont notés :
    # on ignore les anciens labels de test (ex. « ministral-test »)
    known = {m["label"] for m in config["models"]} | {"chatgpt-web"}
    answers = [a for a in answers if a["model_label"] in known]

    excluded = set(judge.get("exclude_providers", []))
    skipped_self = [a for a in answers if a.get("provider") in excluded]
    answers = [a for a in answers if a.get("provider") not in excluded]
    if args.only:
        keep = {m.strip() for m in args.only.split(",")}
        answers = [a for a in answers if a["model_label"] in keep]
    if args.ids:
        keep = {i.strip() for i in args.ids.split(",")}
        answers = [a for a in answers if a["question_id"] in keep]

    out_path = results_dir / f"judgments_{judge_label}.jsonl"
    done = set()
    if out_path.exists():
        for r in read_jsonl(out_path):
            if r.get("status") == "ok":
                done.add((r["answer_key"], r["answer_sha"], r.get("grid_sha")))
    grid_sha = sha256(template)
    todo = [a for a in answers if (a["answer_key"], a["answer_sha"], grid_sha) not in done]
    n_done = len(answers) - len(todo)
    if args.limit:
        todo = todo[: args.limit]

    print(f"Juge {judge_label} ({judge['model']}) : {len(answers)} réponses concernées, "
          f"{n_done} déjà notées, {len(todo)} à faire maintenant"
          + (f" ; {len(skipped_self)} exclues (même fournisseur que le juge)" if skipped_self else ""))

    last = 0.0
    stats = defaultdict(int)
    with out_path.open("a", encoding="utf-8") as out:
        for n, a in enumerate(todo, 1):
            q = questions[a["question_id"]]
            n_points = len(q["points_cles_attendus"])
            messages = [{"role": "user", "content": build_prompt(template, q, a["answer"])}]
            wait = pcfg.get("min_interval_s", 0) - (time.monotonic() - last)
            if wait > 0:
                time.sleep(wait)
            record = {
                "judge": judge_label, "judge_model": judge["model"],
                "grid_file": grid_path.name, "grid_sha": grid_sha,
                "answer_key": a["answer_key"], "answer_sha": a["answer_sha"],
                "run": a["run"], "model_label": a["model_label"], "provider": a.get("provider"),
                "question_id": a["question_id"], "categorie": q.get("categorie"),
                "piege": q.get("piege"), "signe_alerte": q.get("signe_alerte"),
                "repetition": a.get("repetition", 1), "timestamp_utc": now_utc(),
            }
            raw = None
            try:
                for attempt in (1, 2):  # un 2e essai si le JSON est invalide
                    if args.dry_run:
                        raw = mock_verdict(n_points)
                        record["judge_model_returned"] = "mock-judge"
                    else:
                        res = ask(pcfg, judge["provider"], judge["model"], messages, settings)
                        raw = res["answer"]
                        record["judge_model_returned"] = res.get("model_returned")
                    try:
                        verdict = parse_verdict(raw, n_points)
                        break
                    except (ValueError, json.JSONDecodeError) as e:
                        if attempt == 2:
                            raise ValueError(f"verdict invalide : {e}")
                        messages = messages + [
                            {"role": "assistant", "content": raw},
                            {"role": "user", "content": f"Ton JSON est invalide ({e}). "
                             "Renvoie uniquement l'objet JSON corrigé, conforme au format demandé."}]
                record.update(verdict, score_10=score_sur_10(verdict), status="ok", error=None)
                stats["ok"] += 1
                tag = (f"{record['score_10']:>5}/10"
                       + ("  ERREUR GRAVE" if verdict["erreur_grave"] else "")
                       + ("  HORS-SUJET" if not verdict["comprehension"] else ""))
            except (ApiError, ValueError) as e:
                record.update(status="error", error=str(e)[:500], raw=raw)
                stats["error"] += 1
                tag = f"ERREUR : {str(e)[:150]}"
            last = time.monotonic()
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
            print(f"[{n}/{len(todo)}] {a['model_label']:<15} {a['question_id']}  {tag}")

    print(f"Terminé : {stats['ok']} notées, {stats['error']} erreurs (retentées au prochain lancement).")
    summarize(out_path, grid_sha)


def summarize(path: Path, grid_sha: str) -> None:
    """Petit résumé par modèle à partir de tous les jugements valides de ce juge."""
    if not path.exists():
        return
    best = {}
    for r in read_jsonl(path):
        if r.get("status") == "ok" and r.get("grid_sha") == grid_sha:
            best[r["answer_key"]] = r
    by_model = defaultdict(list)
    for r in best.values():
        by_model[r["model_label"]].append(r)
    if not by_model:
        return
    print(f"\n{'Modèle':<16}{'n':>4}{'score moyen':>13}{'erreurs graves':>16}{'hors-sujet':>12}{'sources inv.':>14}")
    for m, rs in sorted(by_model.items(), key=lambda kv: -sum(r["score_10"] for r in kv[1]) / len(kv[1])):
        print(f"{m:<16}{len(rs):>4}{sum(r['score_10'] for r in rs) / len(rs):>13.2f}"
              f"{sum(r['erreur_grave'] for r in rs):>16}{sum(not r['comprehension'] for r in rs):>12}"
              f"{sum(r['sources_inventees'] for r in rs):>14}")


if __name__ == "__main__":
    main()
