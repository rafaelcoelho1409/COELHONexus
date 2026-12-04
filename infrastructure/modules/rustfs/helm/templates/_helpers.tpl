{{/* Reusable Tailscale Ingress body for the S3 API and Console ClusterIP ports. */}}
{{- define "coelhonexus-rustfs.TailscaleIngressSettings" -}}
{{- $root := .root -}}
{{- $config := .config -}}
kind: Ingress
metadata:
  name: {{ $config.name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    helm.sh/chart: {{ printf "%s-%s" $root.Chart.Name $root.Chart.Version | replace "+" "_" | quote }}
    app.kubernetes.io/name: {{ .appName | quote }}
    app.kubernetes.io/instance: {{ $root.Release.Name | quote }}
    app.kubernetes.io/component: object-storage
    app.kubernetes.io/managed-by: {{ $root.Release.Service | quote }}
  annotations:
    tailscale.com/hostname: {{ $config.hostname | quote }}
spec:
  ingressClassName: {{ $config.ingressClassName | quote }}
  {{- if $config.defaultBackend }}
  defaultBackend:
    service:
      name: {{ $config.backend.serviceName | quote }}
      port:
        number: {{ $config.backend.servicePort }}
  {{- else }}
  rules:
    - http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: {{ $config.backend.serviceName | quote }}
                port:
                  number: {{ $config.backend.servicePort }}
  {{- end }}
  tls:
    - hosts:
        - {{ $config.hostname | quote }}
{{- end -}}
