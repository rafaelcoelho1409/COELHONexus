{{- define "coelhonexus-langfuse.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "coelhonexus-langfuse.selectorLabels" -}}
app.kubernetes.io/name: "langfuse"
app.kubernetes.io/instance: {{ include "coelhonexus-langfuse.fullname" .root | quote }}
{{- end -}}

{{- define "coelhonexus-langfuse.labels" -}}
{{- $root := .root -}}
{{- $component := .component | default "llm-observability" -}}
helm.sh/chart: {{ printf "%s-%s" $root.Chart.Name $root.Chart.Version | replace "+" "_" | quote }}
{{ include "coelhonexus-langfuse.selectorLabels" (dict "root" $root) }}
app.kubernetes.io/version: {{ $root.Chart.AppVersion | quote }}
app.kubernetes.io/component: {{ $component | quote }}
app.kubernetes.io/managed-by: {{ $root.Release.Service | quote }}
{{- end -}}

{{/* Retained Secret metadata for the ClickHouse Operator's internal credentials. */}}
{{- define "coelhonexus-langfuse.ClickHouseOperatorSecretSettings" -}}
{{- $root := .root -}}
kind: Secret
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-langfuse.labels" (dict "root" $root "component" "clickhouse-operator-credentials") | nindent 4 }}
  annotations:
    "helm.sh/resource-policy": "keep"
type: Opaque
{{- end -}}

{{- define "coelhonexus-langfuse.TailscaleIngressSettings" -}}
{{- $root := .root -}}
{{- $ingress := $root.Values.tailscaleIngress -}}
{{- $fqdn := printf "%s.%s" $ingress.hostname $ingress.domain -}}
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: {{ printf "%s-tailscale" (include "coelhonexus-langfuse.fullname" $root) | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-langfuse.labels" (dict "root" $root "component" "tailscale-ingress") | nindent 4 }}
spec:
  ingressClassName: {{ $ingress.ingressClassName | quote }}
  tls:
    - hosts:
        - {{ $fqdn | quote }}
      secretName: {{ $fqdn | quote }}
  rules:
    - host: {{ $fqdn | quote }}
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: {{ $ingress.serviceName | quote }}
                port:
                  number: {{ $ingress.servicePort }}
{{- end -}}
