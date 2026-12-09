{{/*
Generate image name
Usage: {{ include "coelhonexus.imageName" (dict "appName" "server" "root" .) }}
Images are specified with full registry path in values.yaml
*/}}
{{- define "coelhonexus.imageName" -}}
{{- index .root.Values .appName "image" -}}
{{- end -}}


{{/*
Common environment variables for all services (non-sensitive)
Credentials are loaded from secret via secretRef
*/}}
{{- define "coelhonexus.commonEnvVars" -}}
ENVIRONMENT: "{{ .Values.environment }}"
SERVER_HOST: "coelhonexus-server"
LLM_ENDPOINT_URL: "{{ .Values.llm.endpoint.url }}"
LLM_API_KEY: "{{ .Values.llm.endpoint.apiKey }}"
LLM_MODEL: "{{ .Values.llm.endpoint.model }}"
RUSTFS_HOST: "{{ .Values.rustfs.host }}"
RUSTFS_PORT: "{{ .Values.rustfs.port }}"
RUSTFS_ENDPOINT: "{{ .Values.rustfs.endpoint }}"
RUSTFS_BUCKET_COELHONEXUS: "{{ .Values.rustfs.bucket }}"
POSTGRES_HOST: "{{ .Values.postgresql.host }}"
POSTGRES_PORT: "{{ .Values.postgresql.port }}"
POSTGRES_USER: "{{ .Values.postgresql.user }}"
POSTGRES_DATABASE: "{{ .Values.postgresql.database }}"
NEO4J_URI: "{{ .Values.neo4j.uri }}"
QDRANT_URL: "{{ .Values.qdrant.url }}"
QDRANT_PORT: "{{ .Values.qdrant.port }}"
ELASTICSEARCH_HOST: "{{ .Values.elasticsearch.host }}"
ELASTICSEARCH_USERNAME: "{{ .Values.elasticsearch.username }}"
ELASTICSEARCH_VERIFY_CERTS: "false"
# Playwright CDP endpoints (browser automation, bypasses IP blocking)
PLAYWRIGHT_CDP_HEADLESS: "{{ .Values.playwright.cdp_headless }}"
PLAYWRIGHT_CDP_HEADED: "{{ .Values.playwright.cdp_headed }}"
# Embedding model (NVIDIA NIM API — see docs/NVIDIA-NIM-EMBEDDING-MODELS.md)
NVIDIA_EMBEDDING_MODEL: "{{ .Values.embedding.model }}"
# OpenTelemetry (2026-05-12 night) — dual-export to Alloy (LGTM) + LangFuse v3.
# Set OTEL_EXPORTER_OTLP_ENDPOINT to Alloy's OTLP gRPC receiver (typically
# alloy.monitoring.svc.cluster.local:4317). Set LANGFUSE_OTLP_ENDPOINT to the
# LangFuse v3 OTLP endpoint pattern (`<host>/api/public/otel`).
# Leave OTEL_EXPORTER_OTLP_ENDPOINT empty in dev to disable the pipeline entirely.
OTEL_EXPORTER_OTLP_ENDPOINT: "{{ .Values.otel.alloy_endpoint }}"
OTEL_SERVICE_NAME: "{{ .Values.otel.service_name }}"
OTEL_SERVICE_VERSION: "{{ .Values.otel.service_version }}"
OTEL_RESOURCE_ATTRIBUTES: "deployment.environment={{ .Values.environment }},service.namespace=coelhonexus"
LANGFUSE_OTLP_ENDPOINT: "{{ .Values.otel.langfuse_otlp_endpoint }}"
# Opt into stable HTTP/database conventions plus the latest GenAI attributes
# (`gen_ai.*`). The GenAI mode remains Development upstream; pin and review it
# on OTel upgrades. Stable HTTP/database names keep instrumentation consistent.
OTEL_SEMCONV_STABILITY_OPT_IN: "gen_ai_latest_experimental,http,database"
# Keep trace-based exemplars enabled so sampled workflow measurements link to
# their active traces through Alloy remote_write and Mimir.
OTEL_METRICS_EXEMPLAR_FILTER: "trace_based"
# LiteLLM v2 OTel — one trace per LLM request following the gen_ai semconv
# above. Replaces the legacy per-deployment span shape. Fail-soft: legacy
# emission still works if the flag is unset, but we want the gen_ai shape
# in both Tempo and LangFuse.
LITELLM_OTEL_V2: "true"
# Deploy-identity attrs propagated to every span/metric via the OTel
# Resource (build_resource in infra/opentelemetry/service.py). `GIT_SHA` lets
# Grafana annotations diff "which deploy regressed?"; the chart version
# carries forward image-tag context. Both are optional — when unset the
# resource builder skips them.
GIT_SHA: {{ .Values.otel.git_sha | default "" | quote }}
HELM_CHART_VERSION: {{ .Chart.Version | quote }}
{{- end -}}


{{/*
ConfigMap settings
*/}}
{{- define "coelhonexus.ConfigMapSettings" -}}
kind: ConfigMap
metadata:
  name: coelhonexus-{{ .appName }}-configmap
  namespace: {{ .root.Release.Namespace }}
{{- end -}}


{{/*
Deployment settings
*/}}
{{- define "coelhonexus.DeploymentSettings" -}}
kind: Deployment
metadata:
  name: coelhonexus-{{ .appName }}
  namespace: {{ .root.Release.Namespace }}
  labels:
    app.kubernetes.io/name: {{ .root.Chart.Name }}
    app.kubernetes.io/instance: {{ .root.Release.Name }}
    app.kubernetes.io/version: {{ .root.Chart.AppVersion }}
    app.kubernetes.io/component: {{ .appName }}
    app.kubernetes.io/managed-by: {{ .root.Release.Service }}
{{- end -}}


{{/*
Service settings
*/}}
{{- define "coelhonexus.ServiceSettings" -}}
kind: Service
metadata:
  name: coelhonexus-{{ .appName }}
  namespace: {{ .root.Release.Namespace }}
  labels:
    app: coelhonexus-{{ .appName }}
spec:
  selector:
    app: coelhonexus-{{ .appName }}
{{- end -}}


{{/*
PVC settings
*/}}
{{- define "coelhonexus.PVCSettings" -}}
kind: PersistentVolumeClaim
metadata:
  name: coelhonexus-{{ .appName }}-pvc
  namespace: {{ .root.Release.Namespace }}
spec:
  accessModes:
    - ReadWriteOnce
  resources:
    requests:
      storage: {{ index .root.Values .appName "storageSize" }}
  storageClassName: {{ index .root.Values .appName "storageClassName" }}
{{- end -}}


{{/*
Deployment spec settings
*/}}
{{- define "coelhonexus.DeploymentSpecSettings" -}}
selector:
  matchLabels:
    app: coelhonexus-{{ .appName }}
template:
  metadata:
    labels:
      app: coelhonexus-{{ .appName }}
  spec:
    {{- if and (eq .root.Values.environment "production") (.root.Values.registry.imagePullSecret) }}
    imagePullSecrets:
      - name: {{ .root.Values.registry.imagePullSecret }}
    {{- end }}
    #securityContext:
    #  runAsNonRoot: true
    #  runAsUser: 1000
    #  fsGroup: 1000
    containers:
      - name: coelhonexus-{{ .appName }}
        image: {{ include "coelhonexus.imageName" (dict "appName" .appName "root" .root) }}
        imagePullPolicy: {{ index .root.Values .appName "imagePullPolicy" }}
        #securityContext:
        #  allowPrivilegeEscalation: false
        #  capabilities:
        #    drop:
        #      - ALL
        #  readOnlyRootFilesystem: false
        envFrom:
          - configMapRef:
              name: coelhonexus-{{ .appName }}-configmap
        env:
          {{- include "coelhonexus.secretEnvVars" .root | nindent 10 }}
          {{- if .root.Values.llmCredentials.manageKek }}
          - name: KD_CREDS_KEY
            valueFrom:
              secretKeyRef:
                name: {{ .root.Values.llmCredentials.kekSecretName }}
                key: {{ .root.Values.llmCredentials.kekSecretKey }}
                optional: true
          {{- end }}
          {{- if .root.Values.llmCredentials.importEnvKeys }}
          - name: KD_CREDS_IMPORT_ENV
            value: "1"
          {{- end }}
{{- end -}}


{{/*
Secret environment variables - maps secret keys to env var names
Iterates over secretMappings defined in values.yaml
*/}}
{{- define "coelhonexus.secretEnvVars" -}}
{{- range .Values.secretMappings }}
- name: {{ .envName }}
  valueFrom:
    secretKeyRef:
      name: {{ $.Values.secretName }}
      key: {{ .key }}
      optional: true
{{- end }}
{{- end -}}


{{- define "coelhonexus.DeploymentResources" -}}
resources:
  requests:
    memory: {{ index .root.Values .appName "resources" "requests" "memory" }}
    cpu: {{ index .root.Values .appName "resources" "requests" "cpu" }}
  limits:
    memory: {{ index .root.Values .appName "resources" "limits" "memory" }}
    cpu: {{ index .root.Values .appName "resources" "limits" "cpu" }}
{{- end -}}


{{/*
Generate fullname for resources
*/}}
{{- define "coelhonexus.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- end }}


{{/*
Common labels
*/}}
{{- define "coelhonexus.labels" -}}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version | replace "+" "_" }}
{{ include "coelhonexus.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}


{{/*
Selector labels
*/}}
{{- define "coelhonexus.selectorLabels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}


{{/*
Service ports settings - ClusterIP for local (Skaffold), full portsSettings for production (ArgoCD)
Usage: {{ include "coelhonexus.ServicePortsSettings" (dict "appName" "server" "root" .) }}
*/}}
{{- define "coelhonexus.ServicePortsSettings" -}}
{{- if eq .root.Values.environment "local" }}
  type: ClusterIP
  ports:
    {{- range (index .root.Values .appName "portsSettings" "ports") }}
    - name: {{ .name }}
      port: {{ .port }}
      targetPort: {{ .targetPort }}
      protocol: {{ .protocol }}
    {{- end }}
{{- else }}
  {{- toYaml (index .root.Values .appName "portsSettings") | nindent 2 }}
{{- end }}
{{- end -}}


{{/*
Probe settings - renders all probes (startup, liveness, readiness) for a container
Usage: {{ include "coelhonexus.ProbeSettings" (dict "appName" "server" "root" .) }}

Probe execution order:
1. startupProbe  - Runs ONLY during startup, disables liveness/readiness until success
2. livenessProbe - Runs after startup succeeds, restarts pod on failure
3. readinessProbe - Runs after startup succeeds, removes from Service on failure
*/}}
{{- define "coelhonexus.ProbeSettings" -}}
{{- $appConfig := index .root.Values .appName -}}
{{- if $appConfig.startupProbeSettings }}
{{ toYaml $appConfig.startupProbeSettings }}
{{- end }}
{{- if $appConfig.livenessProbeSettings }}
{{ toYaml $appConfig.livenessProbeSettings }}
{{- end }}
{{- if $appConfig.readinessProbeSettings }}
{{ toYaml $appConfig.readinessProbeSettings }}
{{- end }}
{{- end -}}
