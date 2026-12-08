"""Stable YCS skill roles, local paths, virtual folders, and Langfuse names."""

from pathlib import Path


SKILL_ROOT = Path(__file__).parent
SKILL_PATHS = {
    "query_safety": SKILL_ROOT / "query" / "SKILL.md",
    "ask_planner": SKILL_ROOT / "ask" / "planner" / "SKILL.md",
    "ask_elasticsearch_retriever": SKILL_ROOT
    / "ask"
    / "elasticsearch-retriever"
    / "SKILL.md",
    "ask_neo4j_retriever": SKILL_ROOT / "ask" / "neo4j-retriever" / "SKILL.md",
    "ask_qdrant_retriever": SKILL_ROOT / "ask" / "qdrant-retriever" / "SKILL.md",
    "ask_answerer": SKILL_ROOT / "ask" / "answerer" / "SKILL.md",
    "ask_grader": SKILL_ROOT / "ask" / "grader" / "SKILL.md",
    "ask_critic": SKILL_ROOT / "ask" / "critic" / "SKILL.md",
}
SKILL_FOLDERS = {
    "query_safety": "query",
    "ask_planner": "ask/planner",
    "ask_elasticsearch_retriever": "ask/elasticsearch-retriever",
    "ask_neo4j_retriever": "ask/neo4j-retriever",
    "ask_qdrant_retriever": "ask/qdrant-retriever",
    "ask_answerer": "ask/answerer",
    "ask_grader": "ask/grader",
    "ask_critic": "ask/critic",
}
LANGFUSE_NAMES = {
    "query_safety": "coelhonexus.ycs.query.skill.query_safety",
    "ask_planner": "coelhonexus.ycs.ask.skill.planner",
    "ask_elasticsearch_retriever": "coelhonexus.ycs.ask.skill.elasticsearch_retriever",
    "ask_neo4j_retriever": "coelhonexus.ycs.ask.skill.neo4j_retriever",
    "ask_qdrant_retriever": "coelhonexus.ycs.ask.skill.qdrant_retriever",
    "ask_answerer": "coelhonexus.ycs.ask.skill.answerer",
    "ask_grader": "coelhonexus.ycs.ask.skill.grader",
    "ask_critic": "coelhonexus.ycs.ask.skill.critic",
}
