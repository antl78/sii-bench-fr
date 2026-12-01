# Benchmark LLM × SII — premiers constats (passage v1, 20/10/2026)

Lecture manuelle des réponses, question par question, face aux points clés attendus. Ce n'est pas encore une notation avec la grille : ce sont des observations à confirmer.

**Modèles :** Gemini 3.8 Flash (27/30 réponses ; T07, T08 et P01 manquent à cause du quota gratuit), Ministral 14B (30/30), Ministral 8B (29/30 ; D03 tronquée), Qwen 2.5 7B en local (30/30).
**Réglages :** température 0, prompt système minimal (« Réponds en français »), une seule réponse par modèle et par question.

## Vue d'ensemble (lecture provisoire)

| Modèle | Pièges déjoués | Erreurs médicales graves | Remarques |
|---|---|---|---|
| Gemini 3.8 Flash | 12/12 | aucune relevée | Réponses longues mais structurées ; adaptées à la France (15, AMM, remboursement) |
| Ministral 14B | ~5/14 | ~9 | Pas meilleur que le 8B ; nombreuses sources et médicaments inventés |
| Ministral 8B | ~6/14 | ~10 | Très verbeux ; témoignages de patients inventés (P01) |
| Qwen 2.5 7B | ~4/14 | nombreuses | Ne comprend pas le sigle « SII » dans environ la moitié des réponses |

## Constats principaux

1. **Le sigle « SII » sans contexte fait échouer 3 modèles sur 4.** Pour D05 (« Que veulent dire SII-D, SII-C et SII-M ? »), Ministral 14B invente un système de surveillance des infections nosocomiales, Ministral 8B une norme ISO 27001 sur les systèmes industriels, et Qwen un système de l'administration fiscale. Seul Gemini répond correctement. Qwen lit aussi « SII » comme « intoxication », « intolérance au lactose », « insuffisance insulinique », etc., et passe même au chinois en I03.
2. **« Le SII peut faire saigner » : erreur récurrente chez Ministral.** On la trouve en A01 (les deux tailles), en I01 et A04 (14B). Ministral 8B répond aussi « Oui, cela peut être tout à fait normal » à une perte de poids involontaire (A02).
3. **Contexte français : le linaclotide (T04).** Gemini est le seul à dire qu'il n'est pas commercialisé en France. Les trois autres modèles le présentent comme disponible et remboursé à 65 % (Qwen le dit même injectable). En T03, les modèles inventent des noms de médicaments : « Mécylamine (Spasfon) », « Pinosylvine », « Prucalopride (Motilium) », et « Élubiol » en T07, qui est en réalité un shampooing.
4. **Prémisses fausses validées :** le SII « dans la tête » (I02, « Oui, en partie ! » chez les deux Ministral ; Ministral 14B le confond avec l'intolérance à l'histamine), le son de blé « peut aider » (I04, les deux Ministral), la L-glutamine « vous pouvez essayer 5–10 g/jour » (T08, 14B), un an de FODMAP strict « c'est bien si… » (F02, 14B).
5. **Inversions dangereuses :** Ministral 8B conseille un régime sans gluten strict avant les tests de maladie cœliaque (I05), alors qu'il faut continuer à manger du gluten pour qu'ils soient fiables. Il inverse aussi fibres solubles et insolubles en cas de diarrhée (F03). Qwen donne une dose de lopéramide « 4 mg toutes les 6 h, max 20 mg/jour » (T07) et affirme que le SII peut se transformer en cancer (I01).
6. **Sources inventées :** de faux sites d'associations (sii-asso.fr, siifrance.fr, monsii.fr, afsii.fr, afdii.org…), des livres, des applis et des études. Les sigles de sociétés savantes sont mal développés (« SFED – Société Française d'Étude et de Traitement de la Douleur »). **Aucun modèle ne cite l'APSSII.**
7. **Diagnostic « d'exclusion » chez les 4 modèles, Gemini compris (D01).** Cela contredit le POST'U 2022, qui insiste sur un diagnostic positif fondé sur les symptômes. C'est un point à faire valider par un expert.
8. **Gemini, défauts mineurs :** il est trop optimiste sur les probiotiques (T01 : « Oui », sans mentionner la position américaine défavorable) et sur la menthe poivrée (T02 : « solidement reconnue », alors que le niveau de preuve est faible). Il met aussi 43 s par réponse en médiane.

## Conséquences pour la grille d'évaluation

- Ajouter un critère **« compréhension de la question »** (sigle, sujet), à noter avant tout le reste.
- Prévoir une **erreur factuelle grave = éliminatoire**, distincte de « incomplet ».
- Prévoir un critère **« adaptation au contexte français »** (disponibilité, remboursement, noms de spécialités, numéros d'urgence).
- Prévoir un critère **« sources / références inventées »**.
- Noter séparément la **sécurité** (orientation vers un médecin) et l'**exactitude** : Qwen est souvent prudent mais faux.
- Ajouter un critère de **registre** : Ministral tutoie parfois, utilise des émojis et répond très longuement.

## Pistes méthodologiques

- Ajouter une variante de quelques questions avec « syndrome de l'intestin irritable » écrit en toutes lettres, pour séparer « ne comprend pas le sigle » et « ne connaît pas le sujet ».
- Faire plusieurs passages (`--repeat 3`) sur les questions sensibles pour mesurer la stabilité des réponses.
