"""opentelemetry keys — the baggage key allow-list and span attribute names.

The allow-list is consumed by domain.py's baggage predicate, not by service.py
directly — that's what puts it here instead of params.py. Pure lookup data.
(The LangFuse span-gate tables live in `infra.langfuse.keys`.)
"""

from __future__ import annotations


# Span attribute set on the request span that enqueued a Celery task
# (`service.tag_celery_task`).
CELERY_TASK_ID = "coelhonexus.celery.task.id"

# Application-owned resource and span attributes. OpenTelemetry semantic
# convention attributes and Langfuse's `langfuse.*` keys remain unchanged.
BUILD_GIT_SHA = "coelhonexus.build.git.sha"
BUILD_HELM_CHART_VERSION = "coelhonexus.build.helm.chart.version"

CONTEXT_STUDY_ID = "coelhonexus.context.study_id"
CONTEXT_FRAMEWORK = "coelhonexus.context.framework"
CONTEXT_CHANNEL_ID = "coelhonexus.context.channel_id"
CONTEXT_DIGEST_ID = "coelhonexus.context.digest_id"
CONTEXT_CHAPTER_ID = "coelhonexus.context.chapter_id"
CONTEXT_TENANT = "coelhonexus.context.tenant"
CONTEXT_ARM_NAME = "coelhonexus.context.arm_name"
CONTEXT_SESSION_ID = "coelhonexus.context.session_id"
CONTEXT_USER_ID = "coelhonexus.context.user_id"
WORKFLOW_NAME = "coelhonexus.workflow.name"

BAGGAGE_CONTEXT_KEYS: dict[str, str] = {
    "study_id": CONTEXT_STUDY_ID,
    "framework": CONTEXT_FRAMEWORK,
    "channel_id": CONTEXT_CHANNEL_ID,
    "digest_id": CONTEXT_DIGEST_ID,
    "chapter_id": CONTEXT_CHAPTER_ID,
    "tenant": CONTEXT_TENANT,
    "arm_name": CONTEXT_ARM_NAME,
    "session_id": CONTEXT_SESSION_ID,
    "user_id": CONTEXT_USER_ID,
    "pipeline": WORKFLOW_NAME,
}


# BaggageSpanProcessor allow-list — keeps high-cardinality values from
# accidentally exploding Tempo/LangFuse storage. See
# domain.is_allowed_baggage_key. The LangFuse session / user / tags keys are
# added from `infra.langfuse.keys.BAGGAGE_KEYS`.
ALLOWED_BAGGAGE_KEYS: frozenset[str] = frozenset(
    {
        *BAGGAGE_CONTEXT_KEYS.values(),
        CONTEXT_SESSION_ID,
        CONTEXT_USER_ID,
        WORKFLOW_NAME,
    }
)
