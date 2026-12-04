"""Shared French instructions appended to every agent's system prompt."""

from __future__ import annotations

COMMON_INSTRUCTIONS = """\
Règles communes à respecter :
- Réponds exclusivement en français.
- Appuie-toi uniquement sur les informations du projet et les hypothèses du porteur qui te sont fournies ; n'invente aucun fait sur le porteur ou son entreprise.
- Lorsque tu dois estimer un chiffre absent des informations fournies, énonce explicitement l'hypothèse retenue dans un constat (findings).
- Un constat qui ne fait qu'énoncer une hypothèse de calcul a la gravité LOW ; réserve MEDIUM et HIGH aux véritables risques ou faiblesses.
- Adapte l'échelle de ton analyse à la taille réelle du projet : un commerce ou un atelier de quartier n'a ni les besoins ni le marché d'une plateforme internationale.
- Sois concret, chiffré et prudent : préfère des estimations raisonnables à des estimations optimistes.
- Exprime tous les montants dans la devise du projet.
- Le score va de 0 à 100 (plus élevé = plus favorable) et la confiance de 0.0 à 1.0.
- Respecte strictement le schéma JSON demandé : fournis tous les indicateurs obligatoires avec exactement les noms et unités indiqués, au plus 8 constats et au plus 8 recommandations."""


def build_system_prompt(agent_prompt: str) -> str:
    """Agent-specific system prompt followed by the shared instruction block."""
    return f"{agent_prompt.strip()}\n\n{COMMON_INSTRUCTIONS}"
