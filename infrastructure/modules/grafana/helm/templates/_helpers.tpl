{{/* Stable Grafana resource name based on the Helm release. */}}
{{- define "coelhonexus-grafana.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Stable selectors for parent-chart resources. */}}
{{- define "coelhonexus-grafana.selectorLabels" -}}
app.kubernetes.io/name: grafana
app.kubernetes.io/instance: {{ include "coelhonexus-grafana.fullname" .root | quote }}
{{- end -}}

{{/* Common COELHONexus metadata for resources managed by this chart. */}}
{{- define "coelhonexus-grafana.labels" -}}
{{- $root := .root -}}
{{- $component := .component | default "observability-ui" -}}
helm.sh/chart: {{ printf "%s-%s" $root.Chart.Name $root.Chart.Version | replace "+" "_" | quote }}
{{ include "coelhonexus-grafana.selectorLabels" (dict "root" $root) }}
app.kubernetes.io/version: {{ $root.Chart.AppVersion | quote }}
app.kubernetes.io/component: {{ $component | quote }}
app.kubernetes.io/managed-by: {{ $root.Release.Service | quote }}
{{- end -}}

{{/* Parent-chart dashboard ConfigMap identity and metadata. */}}
{{- define "coelhonexus-grafana.ConfigMapSettings" -}}
{{- $root := .root -}}
kind: ConfigMap
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-grafana.labels" (dict "root" $root "component" .component) | nindent 4 }}
    {{- with .extraLabels }}
    {{- toYaml . | nindent 4 }}
    {{- end }}
{{- end -}}

{{/* Helm hook metadata for the idempotent PostgreSQL role/database setup. */}}
{{- define "coelhonexus-grafana.DatabaseBootstrapJobSettings" -}}
{{- $root := .root -}}
kind: Job
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-grafana.labels" (dict "root" $root "component" "database-bootstrap") | nindent 4 }}
  annotations:
    "helm.sh/hook": "pre-install,pre-upgrade"
    "helm.sh/hook-weight": "-5"
    "helm.sh/hook-delete-policy": "before-hook-creation,hook-succeeded"
{{- end -}}

{{/* Tailscale Ingress routed to Grafana's ClusterIP Service. */}}
{{- define "coelhonexus-grafana.TailscaleIngressSettings" -}}
{{- $root := .root -}}
{{- $config := .config -}}
kind: Ingress
metadata:
  name: {{ printf "%s-tailscale" (include "coelhonexus-grafana.fullname" $root) | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-grafana.labels" (dict "root" $root "component" "web-ingress") | nindent 4 }}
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

{{/* Read-only ConfigMap access for sidecars, scoped to listed namespaces. */}}
{{- define "coelhonexus-grafana.SidecarConfigMapRoleSettings" -}}
{{- $root := .root -}}
kind: Role
metadata:
  name: {{ include "coelhonexus-grafana.fullname" $root }}-configmap-reader
  namespace: {{ .namespace | quote }}
  labels:
    {{- include "coelhonexus-grafana.labels" (dict "root" $root "component" "sidecar-rbac") | nindent 4 }}
rules:
  - apiGroups: [""]
    resources: ["configmaps"]
    verbs: ["get", "list", "watch"]
{{- end -}}

{{- define "coelhonexus-grafana.SidecarConfigMapRoleBindingSettings" -}}
{{- $root := .root -}}
kind: RoleBinding
metadata:
  name: {{ include "coelhonexus-grafana.fullname" $root }}-configmap-reader
  namespace: {{ .namespace | quote }}
  labels:
    {{- include "coelhonexus-grafana.labels" (dict "root" $root "component" "sidecar-rbac") | nindent 4 }}
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: Role
  name: {{ include "coelhonexus-grafana.fullname" $root }}-configmap-reader
subjects:
  - kind: ServiceAccount
    name: {{ $root.Values.grafana.serviceAccount.name | quote }}
    namespace: {{ $root.Release.Namespace | quote }}
{{- end -}}
