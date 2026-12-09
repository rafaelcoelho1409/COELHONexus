# Application telemetry signals

The server exports traces and metrics to Alloy over OTLP. Alloy sends traces to
Tempo and metrics to Mimir. Kubernetes container logs remain file-collected by
Alloy; the server and Celery logging format now appends the active trace and span
IDs, which Alloy stores as Loki structured metadata. Grafana's Loki datasource
links those IDs to Tempo.

## Workflow SLIs

The existing FastAPI instrumentation supplies HTTP request duration, request
count, and active-request metrics. `OTEL_SEMCONV_STABILITY_OPT_IN` enables the
stable HTTP and database conventions alongside the project's GenAI convention.
Manual database spans use `db.system.name`, `db.operation.name`, and
`db.collection.name` where applicable.

LangGraph nodes emit bounded run and duration metrics by workflow, stage, node,
and outcome. The BD `trace_run` boundary emits end-to-end duration and run
metrics by feature and outcome. IDs, prompts, and user content are not metric
attributes.

Example Mimir queries (Prometheus names use underscore and unit suffixes):

```promql
histogram_quantile(
  0.95,
  sum by (le, coelhonexus_bd_feature) (
    rate(coelhonexus_bd_workflow_duration_seconds_bucket[5m])
  )
)
```

```promql
sum by (coelhonexus_bd_feature) (
  rate(coelhonexus_bd_workflow_runs_total{coelhonexus_outcome="error"}[5m])
)
/
sum by (coelhonexus_bd_feature) (
  rate(coelhonexus_bd_workflow_runs_total[5m])
)
```

Node-level p95 latency is available from
`coelhonexus_workflow_node_duration_seconds_bucket`, grouped by
`coelhonexus_workflow_name`, `coelhonexus_workflow_stage`, and
`coelhonexus_workflow_node`.

The Python metrics SDK uses trace-based exemplars. Workflow observations are
recorded while their spans are active; Alloy remote write sends exemplars and
Mimir stores up to 100,000 per tenant in its in-memory exemplar buffer. Grafana
can link an exemplar to Tempo when the metric panel has exemplars enabled.

## Pipeline health

The server Helm chart installs Prometheus Operator alerts for Alloy receiver
refusals and exporter failures across traces, metrics, and logs, plus exemplar
drop and send failures. These alerts depend on the existing Alloy ServiceMonitor
and `kube-prometheus-stack` release label.
