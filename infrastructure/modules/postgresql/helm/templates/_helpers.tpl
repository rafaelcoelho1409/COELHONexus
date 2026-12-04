{{/* Keep the resource name stable and within Kubernetes' DNS label limit. */}}
{{- define "coelhonexus-postgresql.fullname" -}}
{{- .Values.postgresql.name | trunc 63 | trimSuffix "-" -}}
{{- end -}}


{{/*
Stable workload selectors. Keep these labels identical on the StatefulSet,
pod template, and Services so upgrades do not replace the workload identity.
*/}}
{{- define "coelhonexus-postgresql.selectorLabels" -}}
app.kubernetes.io/name: {{ .root.Chart.Name | quote }}
app.kubernetes.io/instance: {{ include "coelhonexus-postgresql.fullname" .root | quote }}
{{- end -}}


{{/* Common COELHONexus labels for chart-managed resources. */}}
{{- define "coelhonexus-postgresql.labels" -}}
{{- $root := .root -}}
{{- $component := .component | default "database" -}}
helm.sh/chart: {{ printf "%s-%s" $root.Chart.Name $root.Chart.Version | replace "+" "_" | quote }}
{{ include "coelhonexus-postgresql.selectorLabels" (dict "root" $root) }}
app.kubernetes.io/version: {{ $root.Chart.AppVersion | quote }}
app.kubernetes.io/component: {{ $component | quote }}
app.kubernetes.io/managed-by: {{ $root.Release.Service | quote }}
{{- end -}}


{{/*
Standard ServiceMonitor labels for COELHONexus charts. Use the chart's common
labels, mark the resource as metrics, retain the Prometheus release label, and
allow additional labels without letting them replace the standard selectors.
*/}}
{{- define "coelhonexus-postgresql.serviceMonitorLabels" -}}
{{- $root := .root -}}
{{- $postgresql := $root.Values.postgresql -}}
{{- $chartLabels := include "coelhonexus-postgresql.labels" (dict "root" $root "component" "metrics") | fromYaml -}}
{{- $standardLabels := mergeOverwrite (dict) $chartLabels (dict "release" $postgresql.serviceMonitor.prometheusRelease) -}}
{{- toYaml (mergeOverwrite (dict) $postgresql.serviceMonitor.additionalLabels $standardLabels) -}}
{{- end -}}


{{/*
Canonical ServiceMonitor resource shape for this chart and a pattern for
COELHONexus charts: labels identify the metrics component and Prometheus
release, the selector matches the scraped Service, namespace scope is explicit,
and endpoint settings stay together in values.yaml.
*/}}
{{- define "coelhonexus-postgresql.ServiceMonitorSettings" -}}
{{- $root := .root -}}
{{- $postgresql := $root.Values.postgresql -}}
{{- $serviceMonitor := $postgresql.serviceMonitor -}}
kind: ServiceMonitor
metadata:
  name: {{ include "coelhonexus-postgresql.fullname" $root | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-postgresql.serviceMonitorLabels" (dict "root" $root) | nindent 4 }}
spec:
  selector:
    matchLabels:
      {{- include "coelhonexus-postgresql.selectorLabels" (dict "root" $root) | nindent 6 }}
  namespaceSelector:
    matchNames:
      - {{ $root.Release.Namespace | quote }}
  endpoints:
    {{- toYaml $serviceMonitor.endpoints | nindent 4 }}
{{- end -}}


{{/* StatefulSet identity and metadata; keep workload selectors stable. */}}
{{- define "coelhonexus-postgresql.StatefulSetSettings" -}}
kind: StatefulSet
metadata:
  name: {{ include "coelhonexus-postgresql.fullname" .root | quote }}
  namespace: {{ .root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-postgresql.labels" (dict "root" .root) | nindent 4 }}
{{- end -}}


{{/*
Canonical StatefulSet selector and pod-label structure. Keep selector labels
immutable across upgrades and aligned with the matching Service selectors.
*/}}
{{- define "coelhonexus-postgresql.StatefulSetSpecSettings" -}}
selector:
  matchLabels:
    {{- include "coelhonexus-postgresql.selectorLabels" (dict "root" .root) | nindent 4 }}
template:
  metadata:
    labels:
      {{- include "coelhonexus-postgresql.selectorLabels" (dict "root" .root) | nindent 6 }}
      app.kubernetes.io/component: "database"
{{- end -}}


{{/* PostgreSQL pod runtime/security defaults; use this shape for StatefulSet charts. */}}
{{- define "coelhonexus-postgresql.StatefulSetPodSettings" -}}
{{- $postgresql := .root.Values.postgresql -}}
automountServiceAccountToken: false
enableServiceLinks: false
terminationGracePeriodSeconds: 60
securityContext:
  runAsNonRoot: true
  runAsUser: {{ $postgresql.securityContext.runAsUser }}
  runAsGroup: {{ $postgresql.securityContext.runAsGroup }}
  fsGroup: {{ $postgresql.securityContext.fsGroup }}
  fsGroupChangePolicy: {{ $postgresql.securityContext.fsGroupChangePolicy }}
  seccompProfile:
    type: RuntimeDefault
{{- end -}}


{{/* Persistent data volume template with stable labels and configurable class. */}}
{{- define "coelhonexus-postgresql.StatefulSetVolumeClaimTemplateSettings" -}}
{{- $root := .root -}}
{{- $storage := $root.Values.postgresql.storage -}}
- metadata:
    name: data
    labels:
      {{- include "coelhonexus-postgresql.labels" (dict "root" $root) | nindent 6 }}
  spec:
    accessModes:
      - {{ $storage.accessMode }}
    {{- with $storage.storageClassName }}
    storageClassName: {{ . | quote }}
    {{- end }}
    resources:
      requests:
        storage: {{ $storage.size | quote }}
{{- end -}}


{{/* ClusterIP and headless Service metadata and selector settings. */}}
{{- define "coelhonexus-postgresql.ServiceSettings" -}}
{{- $root := .root -}}
kind: Service
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-postgresql.labels" (dict "root" $root) | nindent 4 }}
spec:
  {{- if .headless }}
  clusterIP: None
  publishNotReadyAddresses: true
  {{- else }}
  type: ClusterIP
  {{- end }}
  selector:
    {{- include "coelhonexus-postgresql.selectorLabels" (dict "root" $root) | nindent 4 }}
{{- end -}}


{{/* Optional Tailscale LoadBalancer Service metadata and selector settings. */}}
{{- define "coelhonexus-postgresql.TailscaleServiceSettings" -}}
{{- $root := .root -}}
kind: Service
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-postgresql.labels" (dict "root" $root) | nindent 4 }}
  annotations:
    tailscale.com/hostname: {{ $root.Values.postgresql.tailscaleService.hostname | quote }}
spec:
  type: LoadBalancer
  loadBalancerClass: tailscale
  selector:
    {{- include "coelhonexus-postgresql.selectorLabels" (dict "root" $root) | nindent 4 }}
{{- end -}}


{{/* Keep the PostgreSQL and optional exporter ports consistent across Services. */}}
{{- define "coelhonexus-postgresql.ServicePortsSettings" -}}
{{- $postgresql := .root.Values.postgresql -}}
ports:
  - name: postgresql
    port: {{ $postgresql.service.port }}
    targetPort: postgresql
    protocol: TCP
  {{- if and .includeMetrics $postgresql.exporter.enabled }}
  - name: metrics
    port: {{ $postgresql.service.metricsPort }}
    targetPort: metrics
    protocol: TCP
  {{- end }}
{{- end -}}


{{/* Render resource requests and limits from the relevant values group. */}}
{{- define "coelhonexus-postgresql.ContainerResources" -}}
resources:
  {{- toYaml .resources | nindent 2 }}
{{- end -}}


{{/*
Render configured probes. PostgreSQL probe commands are supplied by the
calling template so they use the configured role and database. Other
containers provide complete probe objects in their values group.
*/}}
{{- define "coelhonexus-postgresql.ProbeSettings" -}}
{{- $appConfig := .appConfig -}}
{{- if $appConfig.startupProbeSettings }}
{{- if .execCommand }}
startupProbe:
  exec:
    command:{{ toYaml .execCommand | nindent 6 }}
  {{- toYaml $appConfig.startupProbeSettings.startupProbe | nindent 2 }}
{{- else }}
{{ toYaml $appConfig.startupProbeSettings }}
{{- end }}
{{- end }}
{{- if $appConfig.livenessProbeSettings }}
{{- printf "\n" }}
{{- if .execCommand }}
livenessProbe:
  exec:
    command:{{ toYaml .execCommand | nindent 6 }}
  {{- toYaml $appConfig.livenessProbeSettings.livenessProbe | nindent 2 }}
{{- else }}
{{ toYaml $appConfig.livenessProbeSettings }}
{{- end }}
{{- end }}
{{- if $appConfig.readinessProbeSettings }}
{{- printf "\n" }}
{{- if .execCommand }}
readinessProbe:
  exec:
    command:{{ toYaml .execCommand | nindent 6 }}
  {{- toYaml $appConfig.readinessProbeSettings.readinessProbe | nindent 2 }}
{{- else }}
{{ toYaml $appConfig.readinessProbeSettings }}
{{- end }}
{{- end }}
{{- end -}}
