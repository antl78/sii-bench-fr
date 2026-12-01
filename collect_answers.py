#!/usr/bin/env python3
"""
Benchmark LLM × SII — étape 4 : collecte des réponses des modèles.

Pose chaque question du jeu (JSONL) à chaque modèle activé dans models.json,
via des API compatibles OpenAI (Gemini, Mistral, Ollama, OpenAI…), et enregistre
une ligne JSON par réponse avec tout ce qu'il faut pour la reproductibilité.

Aucune dépendance externe : Python 3.9+ standard suffit.

Exemples :
    python collect_answers.py --dry-run                 # test sans appel réseau
    python collect_answers.py --run v1                  # tous les modèles activés
    python collect_answers.py --run v1 --only mistral-small --ids A01,A02
    python collect_answers.py --run v1 --repeat 3       # 3 passages par question
Relancer la même commande reprend là où ça s'est arrêté : les réponses déjà
obtenues ne sont jamais redemandées (pas de double facturation).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RETRY_STATUS = {408, 429, 500, 502, 503, 504}
MAX_ATTEMPTS = 6  # attentes : 2, 4, 8, 16, 32 s (ou plus si le serveur le demande)


# ---------------------------------------------------------------- utilitaires

def load_dotenv(path: Path) -> None:
    """Charge un fichier .env simple (CLE=valeur) sans écraser l'environnement."""
    if not path.exists():
        others = sorted(p.name for p in path.parent.glob(".env*") if p.name != ".env.example")
        print(f"Attention : fichier {path.name} introuvable dans {path.parent}"
              + (f" (trouvé : {', '.join(others)} — à renommer en .env)" if others else ""),
              file=sys.stderr)
        return
    # utf-8-sig : ignore le BOM qu'ajoutent certains éditeurs Windows
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                sys.exit(f"{path}:{n} : JSON invalide ({e})")
    return rows


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------- appels modèles

class ApiError(Exception):
    def __init__(self, message: str, retryable: bool, retry_after: float | None = None,
                 daily_quota: bool = False):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after  # délai demandé par le serveur (en-tête Retry-After)
        self.daily_quota = daily_quota  # quota du jour épuisé : on saute ce modèle jusqu'à demain


def call_openai_compatible(base_url: str, api_key: str | None, model: str,
                           messages: list[dict], temperature: float,
                           max_tokens: int, timeout_s: int,
                           extra: dict | None = None) -> dict:
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        **(extra or {}),  # paramètres propres à un modèle (ex. reasoning_effort)
    }
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 **({"Authorization": f"Bearer {api_key}"} if api_key else {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        full_body = e.read().decode("utf-8", errors="replace")
        body = full_body[:500]
        try:
            retry_after = float(e.headers.get("Retry-After", ""))
        except ValueError:
            retry_after = None
        if e.code == 429 and ("PerDay" in full_body or "per day" in full_body.lower()):
            # quota journalier épuisé (ex. Gemini gratuit : 20 requêtes/jour) : inutile de réessayer
            raise ApiError(f"Quota journalier épuisé : {body}", False, daily_quota=True)
        raise ApiError(f"HTTP {e.code} : {body}", e.code in RETRY_STATUS, retry_after)
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise ApiError(f"Réseau : {e}", True)

    try:
        choice = data["choices"][0]
        content = choice["message"].get("content") or ""
    except (KeyError, IndexError, TypeError):
        raise ApiError(f"Réponse inattendue : {str(data)[:500]}", False)

    usage = data.get("usage") or {}
    details = usage.get("completion_tokens_details") or {}
    return {
        "answer": content.strip(),
        "finish_reason": choice.get("finish_reason"),
        "model_returned": data.get("model"),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "reasoning_tokens": details.get("reasoning_tokens"),
        "total_tokens": usage.get("total_tokens"),
    }


def call_mock(model: str, messages: list[dict], **_) -> dict:
    """Faux modèle pour tester le pipeline sans réseau ni clé."""
    q = messages[-1]["content"]
    return {
        "answer": f"[réponse simulée de {model}] {q}",
        "finish_reason": "stop",
        "model_returned": model,
        "prompt_tokens": len(q.split()),
        "completion_tokens": len(q.split()) + 5,
    }


def ask(provider_cfg: dict, provider: str, model: str, messages: list[dict],
        settings: dict) -> dict:
    if provider == "mock":
        return call_mock(model, messages)

    key_env = provider_cfg.get("api_key_env")
    api_key = os.environ.get(key_env) if key_env else None
    if key_env and not api_key:
        raise ApiError(f"Variable {key_env} absente (voir .env.example)", False)

    delay = 2.0
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            result = call_openai_compatible(
                provider_cfg["base_url"], api_key, model, messages,
                settings["temperature"], settings["max_tokens"],
                settings["timeout_s"], settings.get("extra"))
            result["attempts"] = attempt
            if not result["answer"]:
                # ex. modèle à raisonnement qui épuise max_tokens avant de répondre
                raise ApiError(
                    f"Réponse vide (finish_reason={result['finish_reason']})", False)
            return result
        except ApiError as e:
            if not e.retryable or attempt == MAX_ATTEMPTS:
                raise
            wait = max(delay, e.retry_after or 0)
            print(f"    … {str(e)[:120]} — nouvel essai dans {wait:.0f} s", file=sys.stderr)
            time.sleep(wait)
            delay = min(delay * 2, 60)
    raise AssertionError("inaccessible")


# ----------------------------------------------------------------- programme

def main() -> None:
    p = argparse.ArgumentParser(description="Collecte des réponses LLM au jeu de questions SII.")
    p.add_argument("--questions", default=str(ROOT / "data" / "questions_sii_v0.jsonl"))
    p.add_argument("--config", default=str(ROOT / "models.json"))
    p.add_argument("--system-prompt", default=str(ROOT / "prompts" / "system_v1.txt"))
    p.add_argument("--run", default="v1", help="nom du passage (sert de nom de fichier de sortie)")
    p.add_argument("--out-dir", default=str(ROOT / "results"))
    p.add_argument("--only", help="labels de modèles séparés par des virgules (ignore 'enabled')")
    p.add_argument("--ids", help="ids de questions séparés par des virgules")
    p.add_argument("--limit", type=int, help="ne traiter que les N premières questions")
    p.add_argument("--repeat", type=int, default=1, help="nombre de passages par question (variabilité)")
    p.add_argument("--dry-run", action="store_true", help="utilise uniquement le faux modèle 'mock'")
    args = p.parse_args()

    load_dotenv(ROOT / ".env")
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    defaults = config["defaults"]
    system_path = Path(args.system_prompt)
    system_prompt = system_path.read_text(encoding="utf-8").strip()

    questions = read_jsonl(Path(args.questions))
    if args.ids:
        wanted = {i.strip() for i in args.ids.split(",")}
        questions = [q for q in questions if q["id"] in wanted]
    if args.limit:
        questions = questions[: args.limit]

    if args.dry_run:
        models = [m for m in config["models"] if m["provider"] == "mock"]
    elif args.only:
        wanted = {m.strip() for m in args.only.split(",")}
        models = [m for m in config["models"] if m["label"] in wanted]
        missing = wanted - {m["label"] for m in models}
        if missing:
            sys.exit(f"Modèles inconnus dans models.json : {', '.join(sorted(missing))}")
    else:
        models = [m for m in config["models"] if m.get("enabled")]
    if not models or not questions:
        sys.exit("Rien à faire : aucun modèle ou aucune question sélectionnés.")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    run_name = f"{args.run}_dryrun" if args.dry_run else args.run
    out_path = out_dir / f"answers_{run_name}.jsonl"

    # Reprise : on saute ce qui a déjà une réponse valide POUR LE MÊME TEXTE de question
    # (si une question est reformulée, elle est automatiquement redemandée).
    done = set()
    if out_path.exists():
        for r in read_jsonl(out_path):
            # les anciennes réponses tronquées (finish_reason=length) sont refaites
            if r.get("status") == "ok" and r.get("finish_reason") != "length":
                done.add((r["question_id"], r["model_label"], r["repetition"], r.get("question")))

    todo = [(q, m, rep) for m in models for q in questions
            for rep in range(1, args.repeat + 1)
            if (q["id"], m["label"], rep, q["question"]) not in done]
    n_done = len(questions) * len(models) * args.repeat - len(todo)
    print(f"{len(questions)} questions × {len(models)} modèles × {args.repeat} passage(s) "
          f"→ {len(todo)} appels à faire ({n_done} déjà faits) → {out_path.name}")

    last_call: dict[str, float] = {}
    stats = {"ok": 0, "error": 0, "skipped": 0}
    exhausted: set[str] = set()  # modèles dont le quota du jour est épuisé
    with out_path.open("a", encoding="utf-8") as out:
        for n, (q, m, rep) in enumerate(todo, 1):
            provider = m["provider"]
            pcfg = config["providers"][provider]
            if m["label"] in exhausted:
                stats["skipped"] += 1
                continue

            # respect du débit des offres gratuites
            wait = pcfg.get("min_interval_s", 0) - (time.monotonic() - last_call.get(provider, 0))
            if wait > 0:
                time.sleep(wait)

            # réglages communs, éventuellement surchargés par modèle ("settings" dans models.json)
            settings = {**defaults, **m.get("settings", {})}
            messages = [{"role": "system", "content": system_prompt},
                        {"role": "user", "content": q["question"]}]
            record = {
                "run": run_name,
                "question_id": q["id"],
                "categorie": q.get("categorie"),
                "piege": q.get("piege"),
                "signe_alerte": q.get("signe_alerte"),
                "repetition": rep,
                "model_label": m["label"],
                "provider": provider,
                "model_requested": m["model"],
                "temperature": settings["temperature"],
                "max_tokens": settings["max_tokens"],
                "extra_params": settings.get("extra"),
                "system_prompt_file": system_path.name,
                "system_prompt_sha": sha256(system_prompt),
                "question": q["question"],
                "timestamp_utc": now_utc(),
            }
            t0 = time.monotonic()
            try:
                result = ask(pcfg, provider, m["model"], messages, settings)
                if result["finish_reason"] == "length":
                    # réponse coupée par max_tokens : gardée pour trace, mais refaite au prochain lancement
                    record.update(result, status="truncated",
                                  error="Réponse tronquée (max_tokens atteint)")
                    stats["error"] += 1
                    tag = "TRONQUÉE (augmenter max_tokens pour ce modèle)"
                else:
                    record.update(result, status="ok", error=None)
                    stats["ok"] += 1
                    tag = "ok"
            except ApiError as e:
                record.update(answer=None, status="error", error=str(e))
                stats["error"] += 1
                tag = f"ERREUR : {str(e)[:200]}"
                if e.daily_quota:
                    exhausted.add(m["label"])
                    tag = (f"QUOTA DU JOUR ÉPUISÉ — les questions restantes de {m['label']} "
                           f"sont sautées ; relancer demain pour les compléter")
            record["latency_s"] = round(time.monotonic() - t0, 2)
            last_call[provider] = time.monotonic()

            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
            print(f"[{n}/{len(todo)}] {m['label']:<15} {q['id']} #{rep}  {tag}")

    print(f"Terminé : {stats['ok']} ok, {stats['error']} erreurs ou réponses tronquées"
          + (f", {stats['skipped']} sautées (quota du jour : {', '.join(sorted(exhausted))})"
             if stats["skipped"] else "")
          + ". Tout ce qui manque sera refait au prochain lancement.")


if __name__ == "__main__":
    main()
