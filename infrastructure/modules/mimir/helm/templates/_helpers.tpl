{{/* Use the Helm release as the stable workload and Service name. */}}
{{- define "coelhonexus-mimir.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Stable selectors shared by the StatefulSet, Services, and ServiceMonitor. */}}
{{- define "coelhonexus-mimir.selectorLabels" -}}
app.kubernetes.io/name: {{ .root.Chart.Name | quote }}
app.kubernetes.io/instance: {{ include "coelhonexus-mimir.fullname" .root | quote }}
{{- end -}}

{{/* Common COELHONexus chart labels for all Mimir resources. */}}
{{- define "coelhonexus-mimir.labels" -}}
{{- $root := .root -}}
{{- $component := .component | default "metrics-storage" -}}
helm.sh/chart: {{ printf "%s-%s" $root.Chart.Name $root.Chart.Version | replace "+" "_" | quote }}
{{ include "coelhonexus-mimir.selectorLabels" (dict "root" $root) }}
app.kubernetes.io/version: {{ $root.Values.mimir.image.tag | quote }}
app.kubernetes.io/component: {{ $component | quote }}
app.kubernetes.io/managed-by: {{ $root.Release.Service | quote }}
{{- end -}}

{{/* ConfigMap identity and standard metadata for Mimir configuration. */}}
{{- define "coelhonexus-mimir.ConfigMapSettings" -}}
{{- $root := .root -}}
kind: ConfigMap
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-mimir.labels" (dict "root" $root "component" .component) | nindent 4 }}
{{- end -}}

{{/* Helm hook identity and standard metadata for RustFS bucket bootstrap. */}}
{{- define "coelhonexus-mimir.BucketBootstrapJobSettings" -}}
{{- $root := .root -}}
kind: Job
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-mimir.labels" (dict "root" $root "component" "storage-bootstrap") | nindent 4 }}
  annotations:
    "helm.sh/hook": "pre-install,pre-upgrade"
    "helm.sh/hook-weight": "-5"
    "helm.sh/hook-delete-policy": "before-hook-creation,hook-succeeded"
{{- end -}}

{{/* StatefulSet identity and metadata. */}}
{{- define "coelhonexus-mimir.StatefulSetSettings" -}}
kind: StatefulSet
metadata:
  name: {{ include "coelhonexus-mimir.fullname" .root | quote }}
  namespace: {{ .root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-mimir.labels" (dict "root" .root) | nindent 4 }}
{{- end -}}

{{/* Stable StatefulSet selectors, pod labels, and rollout annotations. */}}
{{- define "coelhonexus-mimir.StatefulSetSpecSettings" -}}
selector:
  matchLabels:
    {{- include "coelhonexus-mimir.selectorLabels" (dict "root" .root) | nindent 4 }}
template:
  metadata:
    labels:
      {{- include "coelhonexus-mimir.selectorLabels" (dict "root" .root) | nindent 6 }}
      app.kubernetes.io/component: "metrics-storage"
    annotations:
      checksum/config: {{ include (print .root.Template.BasePath "/configmap.yaml") .root | sha256sum | quote }}
      {{- with .root.Values.mimir.podAnnotations }}
      {{- toYaml . | nindent 6 }}
      {{- end }}
{{- end -}}

{{/* Mimir StatefulSet pod runtime defaults and security context. */}}
{{- define "coelhonexus-mimir.StatefulSetPodSettings" -}}
{{- $mimir := .root.Values.mimir -}}
automountServiceAccountToken: false
enableServiceLinks: false
terminationGracePeriodSeconds: 120
securityContext:
  {{- toYaml $mimir.podSecurityContext | nindent 2 }}
{{- end -}}

{{/* Persistent WAL and working-data volume template. */}}
{{- define "coelhonexus-mimir.StatefulSetVolumeClaimTemplateSettings" -}}
{{- $root := .root -}}
{{- $persistence := $root.Values.mimir.persistence -}}
- metadata:
    name: data
    labels:
      {{- include "coelhonexus-mimir.labels" (dict "root" $root "component" "storage") | nindent 6 }}
  spec:
    accessModes:
      - {{ $persistence.accessMode }}
    {{- with $persistence.storageClassName }}
    storageClassName: {{ . | quote }}
    {{- end }}
    resources:
      requests:
        storage: {{ $persistence.size | quote }}
{{- end -}}

{{/* Keep container resource requests and limits together in the chart values. */}}
{{- define "coelhonexus-mimir.ContainerResources" -}}
resources:
  {{- toYaml .resources | nindent 2 }}
{{- end -}}

{{/* Startup, readiness, and optional liveness probes from their settings groups. */}}
{{- define "coelhonexus-mimir.ProbeSettings" -}}
{{- $mimir := .appConfig -}}
startupProbe:{{ toYaml $mimir.startupProbeSettings.startupProbe | nindent 2 }}
readinessProbe:{{ toYaml $mimir.readinessProbeSettings.readinessProbe | nindent 2 }}
{{- with $mimir.livenessProbeSettings }}
livenessProbe:{{ toYaml $mimir.livenessProbeSettings.livenessProbe | nindent 2 }}
{{- end }}
{{- end -}}

{{/* ClusterIP and headless Service metadata and selector settings. */}}
{{- define "coelhonexus-mimir.ServiceSettings" -}}
{{- $root := .root -}}
{{- $mimir := $root.Values.mimir -}}
{{- $component := .component | default "service" -}}
kind: Service
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-mimir.labels" (dict "root" $root "component" $component) | nindent 4 }}
spec:
  {{- if .headless }}
  clusterIP: None
  publishNotReadyAddresses: true
  {{- else }}
  type: {{ $mimir.service.type }}
  {{- end }}
  selector:
    {{- include "coelhonexus-mimir.selectorLabels" (dict "root" $root) | nindent 4 }}
  ports:
    - name: http
      port: {{ $mimir.service.port }}
      targetPort: http
      protocol: TCP
    {{- if .headless }}
    - name: grpc
      port: {{ $mimir.service.grpcPort }}
      targetPort: grpc
      protocol: TCP
    {{- end }}
{{- end -}}

{{/* Standard ServiceMonitor metadata, selector, scope, and scrape endpoints. */}}
{{- define "coelhonexus-mimir.ServiceMonitorSettings" -}}
{{- $root := .root -}}
{{- $serviceMonitor := $root.Values.mimir.serviceMonitor -}}
kind: ServiceMonitor
metadata:
  name: {{ include "coelhonexus-mimir.fullname" $root | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- $chartLabels := include "coelhonexus-mimir.labels" (dict "root" $root "component" "metrics") | fromYaml -}}
    {{- $standardLabels := mergeOverwrite (dict) $chartLabels (dict "release" $serviceMonitor.prometheusRelease) -}}
    {{- toYaml (mergeOverwrite (dict) $serviceMonitor.additionalLabels $standardLabels) | nindent 4 }}
spec:
  selector:
    matchLabels:
      {{- include "coelhonexus-mimir.selectorLabels" (dict "root" $root) | nindent 6 }}
      app.kubernetes.io/component: "service"
  namespaceSelector:
    matchNames:
      - {{ $root.Release.Namespace | quote }}
  endpoints:
    {{- toYaml $serviceMonitor.endpoints | nindent 4 }}
{{- end -}}
