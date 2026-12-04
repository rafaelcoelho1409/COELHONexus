{{/* Stable selectors matching the upstream Valkey dependency's pod labels. */}}
{{- define "coelhonexus-valkey.selectorLabels" -}}
app.kubernetes.io/name: valkey
app.kubernetes.io/instance: {{ .root.Release.Name | quote }}
{{- end -}}

{{/* Common COELHO Nexus labels for resources managed by the parent chart. */}}
{{- define "coelhonexus-valkey.labels" -}}
{{- $root := .root -}}
{{- $component := .component | default "cache" -}}
helm.sh/chart: {{ printf "%s-%s" $root.Chart.Name $root.Chart.Version | replace "+" "_" | quote }}
{{ include "coelhonexus-valkey.selectorLabels" (dict "root" $root) }}
app.kubernetes.io/version: {{ $root.Chart.AppVersion | quote }}
app.kubernetes.io/component: {{ $component | quote }}
app.kubernetes.io/managed-by: {{ $root.Release.Service | quote }}
{{- end -}}

{{/* Optional Tailscale Service metadata and selector settings. */}}
{{- define "coelhonexus-valkey.TailscaleServiceSettings" -}}
{{- $root := .root -}}
kind: Service
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-valkey.labels" (dict "root" $root "component" "tailscale-service") | nindent 4 }}
  annotations:
    tailscale.com/hostname: {{ $root.Values.tailscale.hostname | quote }}
spec:
  loadBalancerClass: tailscale
  selector:
    {{- include "coelhonexus-valkey.selectorLabels" (dict "root" $root) | nindent 4 }}
{{- end -}}

{{/* Service type and port settings shared with the upstream Valkey service. */}}
{{- define "coelhonexus-valkey.ServicePortsSettings" -}}
{{- $service := .root.Values.valkey.service -}}
type: {{ .serviceType | default $service.type }}
ports:
  - name: tcp
    port: {{ $service.port }}
    targetPort: tcp
    protocol: TCP
{{- end -}}
