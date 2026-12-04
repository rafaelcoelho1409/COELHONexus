{{/* Stable COELHONexus resource name based on the Helm release. */}}
{{- define "coelhonexus-qdrant.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Stable labels shared by module-owned resources. */}}
{{- define "coelhonexus-qdrant.selectorLabels" -}}
app.kubernetes.io/name: "qdrant"
app.kubernetes.io/instance: {{ include "coelhonexus-qdrant.fullname" .root | quote }}
{{- end -}}

{{/* Common COELHONexus labels for custom chart resources. */}}
{{- define "coelhonexus-qdrant.labels" -}}
{{- $root := .root -}}
{{- $component := .component | default "vector-database" -}}
helm.sh/chart: {{ printf "%s-%s" $root.Chart.Name $root.Chart.Version | replace "+" "_" | quote }}
{{ include "coelhonexus-qdrant.selectorLabels" (dict "root" $root) }}
app.kubernetes.io/version: {{ $root.Values.qdrant.image.tag | quote }}
app.kubernetes.io/component: {{ $component | quote }}
app.kubernetes.io/managed-by: {{ $root.Release.Service | quote }}
{{- end -}}

{{/* Shared metadata for the snapshot backup script ConfigMap. */}}
{{- define "coelhonexus-qdrant.ConfigMapSettings" -}}
{{- $root := .root -}}
kind: ConfigMap
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-qdrant.labels" (dict "root" $root "component" .component) | nindent 4 }}
{{- end -}}

{{/* Helm pre-install/pre-upgrade hook metadata for the RustFS bucket. */}}
{{- define "coelhonexus-qdrant.BucketBootstrapJobSettings" -}}
{{- $root := .root -}}
kind: Job
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-qdrant.labels" (dict "root" $root "component" "storage-bootstrap") | nindent 4 }}
  annotations:
    "helm.sh/hook": "pre-install,pre-upgrade"
    "helm.sh/hook-weight": "-5"
    "helm.sh/hook-delete-policy": "before-hook-creation,hook-succeeded"
{{- end -}}

{{/* Standard metadata for the scheduled collection snapshot CronJob. */}}
{{- define "coelhonexus-qdrant.CronJobSettings" -}}
{{- $root := .root -}}
kind: CronJob
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-qdrant.labels" (dict "root" $root "component" .component) | nindent 4 }}
{{- end -}}

{{/* Standard metadata and target selector for the Qdrant ServiceMonitor. */}}
{{- define "coelhonexus-qdrant.ServiceMonitorSettings" -}}
{{- $root := .root -}}
{{- $monitor := $root.Values.coelhonexus.serviceMonitor -}}
kind: ServiceMonitor
metadata:
  name: {{ include "coelhonexus-qdrant.fullname" $root | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- $labels := include "coelhonexus-qdrant.labels" (dict "root" $root "component" "metrics") | fromYaml -}}
    {{- $standardLabels := mergeOverwrite (dict) $labels (dict "release" $monitor.prometheusRelease) -}}
    {{- toYaml $standardLabels | nindent 4 }}
spec:
  selector:
    matchLabels:
      {{- include "coelhonexus-qdrant.selectorLabels" (dict "root" $root) | nindent 6 }}
  namespaceSelector:
    matchNames:
      - {{ $root.Release.Namespace | quote }}
{{- end -}}

{{/* Tailscale Ingress routed to Qdrant's REST/dashboard ClusterIP port. */}}
{{- define "coelhonexus-qdrant.TailscaleIngressSettings" -}}
{{- $root := .root -}}
{{- $config := .config -}}
kind: Ingress
metadata:
  name: {{ printf "%s-tailscale" (include "coelhonexus-qdrant.fullname" $root) | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-qdrant.labels" (dict "root" $root "component" "web-ingress") | nindent 4 }}
  annotations:
    tailscale.com/hostname: {{ $config.hostname | quote }}
spec:
  ingressClassName: {{ $config.ingressClassName | quote }}
  rules:
    - host: {{ $config.fqdn | quote }}
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: {{ $config.serviceName | quote }}
                port:
                  number: {{ $config.servicePort }}
  tls:
    - hosts:
        - {{ $config.fqdn | quote }}
{{- end -}}
