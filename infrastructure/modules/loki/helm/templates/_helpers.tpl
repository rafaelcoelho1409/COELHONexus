{{/* Stable COELHONexus resource name based on the Helm release. */}}
{{- define "coelhonexus-loki.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Stable selectors shared by module-owned resources. */}}
{{- define "coelhonexus-loki.selectorLabels" -}}
app.kubernetes.io/name: "loki"
app.kubernetes.io/instance: {{ include "coelhonexus-loki.fullname" .root | quote }}
{{- end -}}

{{/* Common COELHONexus labels for module-owned resources. */}}
{{- define "coelhonexus-loki.labels" -}}
{{- $root := .root -}}
{{- $component := .component | default "logs-storage" -}}
helm.sh/chart: {{ printf "%s-%s" $root.Chart.Name $root.Chart.Version | replace "+" "_" | quote }}
{{ include "coelhonexus-loki.selectorLabels" (dict "root" $root) }}
app.kubernetes.io/version: {{ $root.Values.loki.loki.image.tag | quote }}
app.kubernetes.io/component: {{ $component | quote }}
app.kubernetes.io/managed-by: {{ $root.Release.Service | quote }}
{{- end -}}

{{/* Standard ConfigMap identity and metadata. */}}
{{- define "coelhonexus-loki.ConfigMapSettings" -}}
{{- $root := .root -}}
kind: ConfigMap
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-loki.labels" (dict "root" $root "component" .component) | nindent 4 }}
{{- end -}}

{{/* Helm hook identity for idempotent RustFS bucket initialization. */}}
{{- define "coelhonexus-loki.BucketBootstrapJobSettings" -}}
{{- $root := .root -}}
kind: Job
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-loki.labels" (dict "root" $root "component" "storage-bootstrap") | nindent 4 }}
  annotations:
    "helm.sh/hook": "pre-install,pre-upgrade"
    "helm.sh/hook-weight": "-5"
    "helm.sh/hook-delete-policy": "before-hook-creation,hook-succeeded"
{{- end -}}
