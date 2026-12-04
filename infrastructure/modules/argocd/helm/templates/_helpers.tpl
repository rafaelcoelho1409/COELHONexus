{{/* Use the parent Helm release name as the stable Argo CD resource prefix. */}}
{{- define "coelhonexus-argocd.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Labels shared by COELHONexus-owned resources. */}}
{{- define "coelhonexus-argocd.labels" -}}
app.kubernetes.io/name: argocd
app.kubernetes.io/instance: {{ include "coelhonexus-argocd.fullname" .root | quote }}
app.kubernetes.io/component: {{ .component | default "gitops" | quote }}
app.kubernetes.io/managed-by: {{ .root.Release.Service | quote }}
helm.sh/chart: {{ printf "%s-%s" .root.Chart.Name .root.Chart.Version | replace "+" "_" | quote }}
{{- end -}}

{{/* Stable name for the opt-in ImageUpdater custom resource. */}}
{{- define "coelhonexus-argocd.imageUpdaterFullname" -}}
{{- .Values.imageUpdater.name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Optional Tailscale Ingress; Argo CD remains ClusterIP when disabled. */}}
{{- define "coelhonexus-argocd.TailscaleIngressSettings" -}}
{{- $root := .root -}}
{{- $config := .config -}}
kind: Ingress
metadata:
  name: {{ printf "%s-tailscale" (include "coelhonexus-argocd.fullname" $root) | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "coelhonexus-argocd.labels" (dict "root" $root "component" "server-ingress") | nindent 4 }}
  annotations:
    tailscale.com/hostname: {{ $config.hostname | quote }}
spec:
  ingressClassName: {{ $config.ingressClassName | quote }}
  rules:
    - host: {{ printf "%s.%s" $config.hostname $config.domain | quote }}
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
        - {{ printf "%s.%s" $config.hostname $config.domain | quote }}
{{- end -}}
