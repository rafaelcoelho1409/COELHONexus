{{/* Stable resource name based on the current Helm release. */}}
{{- define "coelhonexus-alloy.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Common labels for COELHONexus-owned chart resources. */}}
{{- define "coelhonexus-alloy.labels" -}}
app.kubernetes.io/name: "alloy"
app.kubernetes.io/instance: {{ include "coelhonexus-alloy.fullname" .root | quote }}
app.kubernetes.io/component: {{ .component | default "telemetry-collector" | quote }}
app.kubernetes.io/managed-by: {{ .root.Release.Service | quote }}
helm.sh/chart: {{ printf "%s-%s" .root.Chart.Name .root.Chart.Version | replace "+" "_" | quote }}
app.kubernetes.io/version: {{ .root.Chart.AppVersion | quote }}
{{- end -}}

{{/* ClusterRole metadata for the kubelet API-proxy scrape permission. */}}
{{- define "coelhonexus-alloy.KubeletScrapeClusterRoleSettings" -}}
kind: ClusterRole
metadata:
  name: {{ printf "%s-kubelet-scrape" (include "coelhonexus-alloy.fullname" .root) | quote }}
  labels:
    {{- include "coelhonexus-alloy.labels" (dict "root" .root "component" "kubelet-scrape-rbac") | nindent 4 }}
rules:
  - apiGroups: [""]
    resources: ["nodes/proxy"]
    verbs: ["get"]
{{- end -}}

{{/* ClusterRoleBinding metadata and main collector service account subject. */}}
{{- define "coelhonexus-alloy.KubeletScrapeClusterRoleBindingSettings" -}}
kind: ClusterRoleBinding
metadata:
  name: {{ printf "%s-kubelet-scrape" (include "coelhonexus-alloy.fullname" .root) | quote }}
  labels:
    {{- include "coelhonexus-alloy.labels" (dict "root" .root "component" "kubelet-scrape-rbac") | nindent 4 }}
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: ClusterRole
  name: {{ printf "%s-kubelet-scrape" (include "coelhonexus-alloy.fullname" .root) | quote }}
subjects:
  - kind: ServiceAccount
    name: {{ .root.Values.coelhonexus.kubeletScrape.serviceAccountName | quote }}
    namespace: {{ .root.Release.Namespace | quote }}
{{- end -}}

{{/* ClusterRole metadata and minimal pod discovery permissions for log agents. */}}
{{- define "coelhonexus-alloy.LogsPodDiscoveryClusterRoleSettings" -}}
kind: ClusterRole
metadata:
  name: {{ printf "%s-pod-discovery" (include "coelhonexus-alloy.fullname" .root) | quote }}
  labels:
    {{- include "coelhonexus-alloy.labels" (dict "root" .root "component" "pod-log-discovery-rbac") | nindent 4 }}
rules:
  - apiGroups: [""]
    resources: ["pods"]
    verbs: ["get", "list", "watch"]
{{- end -}}

{{/* ClusterRoleBinding for the log-agent pod discovery service account. */}}
{{- define "coelhonexus-alloy.LogsPodDiscoveryClusterRoleBindingSettings" -}}
kind: ClusterRoleBinding
metadata:
  name: {{ printf "%s-pod-discovery" (include "coelhonexus-alloy.fullname" .root) | quote }}
  labels:
    {{- include "coelhonexus-alloy.labels" (dict "root" .root "component" "pod-log-discovery-rbac") | nindent 4 }}
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: ClusterRole
  name: {{ printf "%s-pod-discovery" (include "coelhonexus-alloy.fullname" .root) | quote }}
subjects:
  - kind: ServiceAccount
    name: {{ .root.Values.alloy.serviceAccount.name | quote }}
    namespace: {{ .root.Release.Namespace | quote }}
{{- end -}}

{{/* Tailscale Ingress routes OTLP/HTTP to Alloy's ClusterIP Service. */}}
{{- define "coelhonexus-alloy.TailscaleIngressSettings" -}}
{{- $root := .root -}}
{{- $config := .config -}}
kind: Ingress
metadata:
  name: {{ printf "%s-tailscale" (include "coelhonexus-alloy.fullname" $root) | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-alloy.labels" (dict "root" $root "component" "otlp-http-ingress") | nindent 4 }}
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
