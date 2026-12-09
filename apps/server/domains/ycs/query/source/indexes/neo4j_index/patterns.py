YCS_CYPHER_BROWSE = """
MATCH (n:YCS)
WHERE  n:Document OR n:Video OR n:Channel OR n:__Entity__
WITH   n,
       head([label IN labels(n) WHERE label <> 'YCS' AND label <> 'COELHONexus']) AS label,
       coalesce(n.id, n.video_id, toString(elementId(n))) AS key
RETURN label,
       key,
       coalesce(n.title, n.name, n.id, key)              AS title,
       coalesce(n.description, n.text, '')               AS snippet,
       coalesce(n.webpage_url, '')                       AS url,
       properties(n)                                     AS properties
ORDER BY label, title
LIMIT  $limit
"""

YCS_CYPHER_SEARCH = """
MATCH (n:YCS)
WHERE  (n:Document OR n:Video OR n:Channel OR n:__Entity__)
  AND  (
        toLower(toString(coalesce(n.title, '')))        CONTAINS $needle
     OR toLower(toString(coalesce(n.name, '')))         CONTAINS $needle
     OR toLower(toString(coalesce(n.id, '')))           CONTAINS $needle
     OR toLower(toString(coalesce(n.video_id, '')))     CONTAINS $needle
     OR toLower(toString(coalesce(n.description, '')))  CONTAINS $needle
     OR toLower(toString(coalesce(n.text, '')))         CONTAINS $needle
  )
WITH   n,
       head([label IN labels(n) WHERE label <> 'YCS' AND label <> 'COELHONexus']) AS label,
       coalesce(n.id, n.video_id, toString(elementId(n))) AS key
RETURN label,
       key,
       coalesce(n.title, n.name, n.id, key)              AS title,
       coalesce(n.description, n.text, '')               AS snippet,
       coalesce(n.webpage_url, '')                       AS url,
       properties(n)                                     AS properties
LIMIT  $limit
"""

# All schema discovery is a YCS-scoped, read-only Cypher query.
SCHEMA_CYPHER_LABELS = """
MATCH (n:YCS)
UNWIND labels(n) AS label
WITH DISTINCT label
WHERE label <> 'YCS' AND label <> 'COELHONexus'
RETURN collect(label) + ['YCS'] AS labels
"""
SCHEMA_CYPHER_RELS = """
MATCH (a:YCS)-[r]->(b:YCS)
RETURN collect(DISTINCT type(r)) AS rels
"""
SCHEMA_CYPHER_PROPS = (
    "MATCH (n:YCS) "
    "UNWIND labels(n) AS nodeLabel "
    "UNWIND keys(n) AS propertyName "
    "WITH DISTINCT nodeLabel, propertyName "
    "WHERE nodeLabel <> 'YCS' AND nodeLabel <> 'COELHONexus' "
    "RETURN [nodeLabel] AS nodeLabels, propertyName, [] AS propertyTypes "
    "ORDER BY nodeLabels, propertyName"
)
# Schema discovery stays inside the YCS app label, even on the shared graph.
SCHEMA_CYPHER_REL_PATTERNS = """
MATCH (a:YCS)-[r]->(b:YCS)
WITH head([label IN labels(a) WHERE label <> 'YCS' AND label <> 'COELHONexus']) AS src,
     type(r) AS rel,
     head([label IN labels(b) WHERE label <> 'YCS' AND label <> 'COELHONexus']) AS dst,
     count(*) AS n
WHERE src IS NOT NULL AND dst IS NOT NULL
RETURN src, rel, dst, n
ORDER BY n DESC
LIMIT 50
"""
SCHEMA_CYPHER_LABEL_SAMPLES = """
MATCH (n:YCS)
WHERE $label IN labels(n)
RETURN n
LIMIT 3
"""
