"""Lexical parameters for YCS Ask research scope detection."""

UNSCOPED_THEME_TERMS = frozenset((
    "a all across are every for in library main major my of overall the these this"
    " topic topics transcript transcripts video videos what which whole entire"
    " theme themes pattern patterns recurring repeated key principal principal"
    " principais temas temas topicos tópicos vídeos videos transcricoes transcrições"
    " todos todas entre ao longo"
).split())
TEMPORAL_FACET_TERMS = (
    "over time", "timeline", "chronolog", "historical", "historically",
    "evolution", "evolve", "change over", "trend", "year", "date",
    "ao longo do tempo", "linha do tempo", "historicamente", "evolução",
    "mudança ao longo", "tendência", "ano",
)
TEMPORAL_REQUEST_TERMS = (
    "time", "timeline", "chronolog", "histor", "evolution", "evolve",
    "change", "trend", "year", "date", "recent", "earlier", "later",
    "before", "after", "tempo", "histór", "evolu", "mudança", "tendência",
    "ano", "antes", "depois",
)
AUDIENCE_FACET_TERMS = (
    "audience", "viewer", "demographic", "audience segment",
    "público", "audiência", "espectador", "demografia",
)
CORPUS_THEME_FACETS = (
    "Which topics are repeated across multiple video transcripts?",
    "What concrete transcript examples support those repeated topics?",
    "Which observations appear in one video only versus more than one video?",
)
PLAN_FALLBACK_TIMEOUT_S = 180.0
PLAN_FALLBACK_ATTEMPTS = 2
