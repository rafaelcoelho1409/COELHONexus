{{/* Stable resource name based on the Helm release. */}}
{{- define "coelhonexus-elasticsearch.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Standard labels for resources owned by this module. */}}
{{- define "coelhonexus-elasticsearch.labels" -}}
app.kubernetes.io/name: elasticsearch
app.kubernetes.io/instance: {{ include "coelhonexus-elasticsearch.fullname" .root | quote }}
app.kubernetes.io/component: {{ .component | default "search-database" | quote }}
app.kubernetes.io/managed-by: {{ .root.Release.Service | quote }}
helm.sh/chart: {{ printf "%s-%s" .root.Chart.Name .root.Chart.Version | replace "+" "_" | quote }}
app.kubernetes.io/version: {{ .root.Chart.AppVersion | quote }}
{{- end -}}

{{/* ECK Elasticsearch resource identity and common metadata. */}}
{{- define "coelhonexus-elasticsearch.ElasticsearchSettings" -}}
{{- $root := .root -}}
kind: Elasticsearch
metadata:
  name: {{ required "elasticsearch.name is required" $root.Values.elasticsearch.name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-elasticsearch.labels" (dict "root" $root "component" "search-database") | nindent 4 }}
{{- end -}}

{{/* ECK node set, pod resources, and persistent data volume settings. */}}
{{- define "coelhonexus-elasticsearch.ElasticsearchNodeSetSettings" -}}
{{- $root := .root -}}
{{- $elasticsearch := $root.Values.elasticsearch -}}
{{- $nodeRoles := required "elasticsearch.nodeRoles must contain at least one role" $elasticsearch.nodeRoles -}}
{{- $storageClass := required "elasticsearch.storageClass is required" $elasticsearch.storageClass -}}
{{- $storageSize := required "elasticsearch.storageSize is required" $elasticsearch.storageSize -}}
- name: {{ required "elasticsearch.nodeSetName is required" $elasticsearch.nodeSetName | quote }}
  count: {{ required "elasticsearch.replicas must be greater than zero" $elasticsearch.replicas }}
  config:
    node.roles: {{ $nodeRoles | toJson }}
    node.store.allow_mmap: {{ $elasticsearch.allowMmap }}
  podTemplate:
    metadata:
      labels:
        {{- include "coelhonexus-elasticsearch.labels" (dict "root" $root "component" "search-node") | nindent 8 }}
    spec:
      containers:
        - name: elasticsearch
          resources:
            requests:
              cpu: {{ required "elasticsearch.cpuRequest is required" $elasticsearch.cpuRequest | quote }}
              memory: {{ required "elasticsearch.memoryRequest is required" $elasticsearch.memoryRequest | quote }}
            limits:
              memory: {{ required "elasticsearch.memoryLimit is required" $elasticsearch.memoryLimit | quote }}
  volumeClaimTemplates:
    - metadata:
        name: elasticsearch-data
      spec:
        accessModes:
          - ReadWriteOnce
        storageClassName: {{ $storageClass | quote }}
        resources:
          requests:
            storage: {{ $storageSize | quote }}
{{- end -}}

{{/* Tailscale Ingress routed to the ECK-managed HTTP ClusterIP Service. */}}
{{- define "coelhonexus-elasticsearch.TailscaleIngressSettings" -}}
{{- $root := .root -}}
{{- $config := .config -}}
kind: Ingress
metadata:
  name: {{ printf "%s-tailscale" (include "coelhonexus-elasticsearch.fullname" $root) | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-elasticsearch.labels" (dict "root" $root "component" "search-api-ingress") | nindent 4 }}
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
                  name: {{ $config.servicePortName | quote }}
  tls:
    - hosts:
        - {{ $config.fqdn | quote }}
{{- end -}}
