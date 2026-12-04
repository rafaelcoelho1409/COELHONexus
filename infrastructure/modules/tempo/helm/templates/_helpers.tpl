{{/* Stable COELHONexus resource name based on the Helm release. */}}
{{- define "coelhonexus-tempo.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Stable selectors shared by module-owned resources. */}}
{{- define "coelhonexus-tempo.selectorLabels" -}}
app.kubernetes.io/name: "tempo"
app.kubernetes.io/instance: {{ include "coelhonexus-tempo.fullname" .root | quote }}
{{- end -}}

{{/* Common COELHONexus labels for module-owned resources. */}}
{{- define "coelhonexus-tempo.labels" -}}
{{- $root := .root -}}
{{- $component := .component | default "traces-storage" -}}
helm.sh/chart: {{ printf "%s-%s" $root.Chart.Name $root.Chart.Version | replace "+" "_" | quote }}
{{ include "coelhonexus-tempo.selectorLabels" (dict "root" $root) }}
app.kubernetes.io/version: {{ $root.Values.tempo.tempo.tag | quote }}
app.kubernetes.io/component: {{ $component | quote }}
app.kubernetes.io/managed-by: {{ $root.Release.Service | quote }}
{{- end -}}

{{/* Standard ConfigMap identity and metadata. */}}
{{- define "coelhonexus-tempo.ConfigMapSettings" -}}
{{- $root := .root -}}
kind: ConfigMap
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-tempo.labels" (dict "root" $root "component" .component) | nindent 4 }}
    {{- with .extraLabels }}
    {{- toYaml . | nindent 4 }}
    {{- end }}
{{- end -}}

{{/* Helm hook identity for idempotent RustFS trace-bucket initialization. */}}
{{- define "coelhonexus-tempo.BucketBootstrapJobSettings" -}}
{{- $root := .root -}}
kind: Job
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-tempo.labels" (dict "root" $root "component" "storage-bootstrap") | nindent 4 }}
  annotations:
    "helm.sh/hook": "pre-install,pre-upgrade"
    "helm.sh/hook-weight": "-5"
    "helm.sh/hook-delete-policy": "before-hook-creation,hook-succeeded"
{{- end -}}
