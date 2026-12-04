{{/* Stable name used by resources from the local Rancher support chart. */}}
{{- define "coelhonexus-rancher.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Labels shared by custom resources owned by the local support chart. */}}
{{- define "coelhonexus-rancher.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .root.Chart.Name .root.Chart.Version | replace "+" "_" | quote }}
app.kubernetes.io/name: rancher
app.kubernetes.io/instance: {{ include "coelhonexus-rancher.fullname" .root | quote }}
app.kubernetes.io/component: {{ .component | default "cluster-management" | quote }}
app.kubernetes.io/version: {{ .config.rancherVersion | default .root.Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .root.Release.Service | quote }}
{{- end -}}

{{/* Common ServiceMonitor metadata and endpoint settings for Rancher metrics. */}}
{{- define "coelhonexus-rancher.ServiceMonitorSettings" -}}
{{- $root := .root -}}
{{- $config := .config -}}
kind: ServiceMonitor
metadata:
  name: {{ include "coelhonexus-rancher.fullname" $root | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- $labels := include "coelhonexus-rancher.labels" (dict "root" $root "component" "metrics" "config" $config) | fromYaml -}}
    {{- $standardLabels := mergeOverwrite (dict) $labels (dict "release" $config.prometheusRelease) -}}
    {{- toYaml $standardLabels | nindent 4 }}
spec:
  selector:
    matchLabels:
      app: {{ $config.serviceSelectorName | quote }}
  namespaceSelector:
    matchNames:
      - {{ $root.Release.Namespace | quote }}
  endpoints:
    - port: http
      path: /metrics
      scheme: http
      interval: {{ $config.scrapeInterval | quote }}
      scrapeTimeout: {{ $config.scrapeTimeout | quote }}
{{- end -}}
