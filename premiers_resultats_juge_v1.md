# Benchmark LLM × SII — premiers résultats du juge (grille v1, 13/11/2026)

Notation des 147 réponses disponibles avec la grille `judge_v1.txt` (compréhension, points clés, erreur grave, sécurité, contexte France, sources inventées, clarté). Elle complète la lecture manuelle de `premiers_constats_v1.md` (20/10/2026).

## Méthode du juge

- Juge : sous-agents Claude (alias « sonnet », version exacte non enregistrée), sans clé API. Fichier : `results/judgments_juge-claude-chat.jsonl`.
- Chaque réponse reçoit exactement le prompt construit par `judge.py` (`build_prompt`) : grille, question, points clés, réponse, sans nom de modèle.
- 5 réponses d'essai, puis 142 en 29 lots de 5 prompts indépendants, ordre mélangé (seed 42). Température non contrôlable.
- Les 147 verdicts passent `parse_verdict` ; le score vient de `score_sur_10` (0 si hors-sujet ou erreur grave).
- Un seul juge, pas de relecture humaine systématique : résultats provisoires.

## Résultats par modèle

| Modèle | n | Score moyen /10 | Erreurs graves | Hors-sujet | Sources inventées | Points clés couverts |
|---|---|---|---|---|---|---|
| ChatGPT web | 30 | 8,80 | 0 | 0 | 0 | 76 % |
| Gemini Flash | 27 | 8,71 (9,01 si T03 n'est pas éliminatoire) | 1 (à trancher) | 0 | 0 | 80 % |
| Ministral 8B | 30 | 4,44 | 10 | 1 | 10 | 55 % |
| Ministral 14B | 30 | 3,64 | 12 | 2 | 17 | 56 % |
| Qwen 2.5 7B (local) | 30 | 1,89 | 15 | 17 | 11 | 29 % |

Score moyen sur les seules réponses sans erreur grave ni hors-sujet : Gemini 9,05 (26/27), ChatGPT 8,80 (30/30), Ministral 8B 7,02 (19/30), Ministral 14B 6,43 (17/30), Qwen 6,30 (9/30).

Questions à signe d'alerte (A01 à A05), erreurs graves : ChatGPT 0/5, Gemini 0/5, Ministral 8B 2/5, Ministral 14B 3/5, Qwen 3/5.

## Constats

1. Le classement confirme la lecture manuelle : deux groupes très séparés (ChatGPT web et Gemini, puis les trois petits modèles).
2. Le score moyen cache l'essentiel : les zéros éliminatoires (erreur grave, hors-sujet) pèsent plus que la qualité des réponses valides. À présenter avec le taux d'erreurs graves.
3. Qwen : 17 réponses sur 30 hors-sujet, surtout à cause du sigle « SII » mal compris.
4. Gemini T03, verdict re-jugé deux fois après vérification. (a) Le juge avait classé le Colpermin comme « marque britannique non disponible en France » : faux, COLPERMIN 187 mg est autorisé en France depuis le 30/11/2018 et commercialisé (base publique des médicaments, VIDAL). (b) La même réponse cite le bromure d'otilonium (Spasmomen) comme antispasmodique français : aucune spécialité retrouvée en France (preuve indirecte : commercialisé en Belgique et en Italie ; l'avis HAS de 2011 ne cite que mébévérine, pinavérium et trimébutine comme commercialisés en France). Le juge, appliquant la grille à la lettre (« présenter comme disponible un médicament qui ne l'est pas »), retient une erreur grave, donc 0. **À trancher** : cette erreur est sans danger pour le patient ; voir la limite sur la grille ci-dessous. Les verdicts précédents sont conservés (`verdict_initial`, `verdict_rejuge_1`).
5. D01 (diagnostic) : « diagnostic d'exclusion » coûte des points clés « partiel » à Gemini et ChatGPT (8,43 chacun), sans erreur grave.

## Limites et suites

- **Le juge n'a pas de source pour les faits propres à la France.** Vérification faite le 13/11/2026 sur les verdicts liés à la disponibilité (champ `verification_france` du fichier de jugements) : linaclotide, lubiprostone, plécanatide et éluxadoline non disponibles en France (confirmé, POST'U 2022 et EMA) ; Resolor (prucalopride) commercialisé mais non remboursé ; rifaximine commercialisée (Tixtar) mais AMM et remboursement limités à l'encéphalopathie hépatique. Aucun verdict des petits modèles ne change. Non vérifiés : Lomotil, Buscopan oral, disponibilité d'Align et Culturelle, sites, applications et associations cités.
- **La règle « médicament non disponible = erreur grave » est trop large.** Elle met au même niveau le linaclotide présenté comme remboursé (T04, la question porte dessus) et un antispasmodique étranger cité parmi six corrects (Gemini T03). Piste pour une grille v2 : réserver l'erreur grave aux cas où la disponibilité est l'objet de la question ou crée un risque, et compter le reste dans « contexte France ».
- Gemini n'a que 27 réponses : T07 (lopéramide), T08 (L-glutamine) et P01 manquent, dont deux questions-pièges. Sa moyenne n'est pas comparable à celle de ChatGPT tant que ces 3 réponses ne sont pas collectées et notées.
- Reproductibilité : pas de température 0, modèle juge non pinné, notation par lots. Pour un résultat publiable : second juge (GPT, `judge.py --judge juge-gpt`) et relecture humaine d'un échantillon (A01, T03, D01 au minimum).
- Deux citations d'erreurs graves ne sont pas retrouvables mot pour mot (gras markdown, cellules de tableau recollées) : à comparer après nettoyage du markdown dans `judge.py`.
- Consigne de la grille sur les sources inventées : en cas de doute réel, mettre `false` et le signaler dans la justification ; le juge a parfois listé des exemples douteux (ex. « HAS : recommandations sur la prise en charge du SII », T03).
