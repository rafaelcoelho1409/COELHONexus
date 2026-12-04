{{/* Stable COELHONexus resource name based on the Helm release. */}}
{{- define "coelhonexus-neo4j.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Stable labels shared by module-owned resources. */}}
{{- define "coelhonexus-neo4j.selectorLabels" -}}
app.kubernetes.io/name: "neo4j"
app.kubernetes.io/instance: {{ include "coelhonexus-neo4j.fullname" .root | quote }}
{{- end -}}

{{/* Common COELHONexus labels for custom chart resources. */}}
{{- define "coelhonexus-neo4j.labels" -}}
{{- $root := .root -}}
{{- $component := .component | default "graph-database" -}}
helm.sh/chart: {{ printf "%s-%s" $root.Chart.Name $root.Chart.Version | replace "+" "_" | quote }}
{{ include "coelhonexus-neo4j.selectorLabels" (dict "root" $root) }}
app.kubernetes.io/version: {{ $root.Chart.AppVersion | quote }}
app.kubernetes.io/component: {{ $component | quote }}
app.kubernetes.io/managed-by: {{ $root.Release.Service | quote }}
{{- end -}}

{{/* Tailscale Ingress routed to Neo4j Browser's HTTP ClusterIP port. */}}
{{- define "coelhonexus-neo4j.TailscaleIngressSettings" -}}
{{- $root := .root -}}
{{- $config := .config -}}
kind: Ingress
metadata:
  name: {{ printf "%s-tailscale" (include "coelhonexus-neo4j.fullname" $root) | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-neo4j.labels" (dict "root" $root "component" "web-ingress") | nindent 4 }}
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
