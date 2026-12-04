{{/* Render image references with optional local-registry prefixes. */}}
{{- define "playwright.imageName" -}}
{{- $image := . -}}
{{- $registry := trimSuffix "/" ($image.registry | default "") -}}
{{- if $registry -}}
{{- printf "%s/%s:%s" $registry $image.repository $image.tag -}}
{{- else -}}
{{- printf "%s:%s" $image.repository $image.tag -}}
{{- end -}}
{{- end -}}

{{/* Stable labels shared by chart-managed resources and selector labels. */}}
{{- define "playwright.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .root.Chart.Name .root.Chart.Version | replace "+" "_" | quote }}
app.kubernetes.io/name: {{ .root.Values.playwright.name | quote }}
app.kubernetes.io/component: {{ .component | quote }}
app.kubernetes.io/instance: {{ .root.Release.Name | quote }}
app.kubernetes.io/version: {{ .root.Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .root.Release.Service | quote }}
{{- end -}}

{{- define "playwright.selectorLabels" -}}
app.kubernetes.io/name: {{ .root.Values.playwright.name | quote }}
app.kubernetes.io/component: {{ .component | quote }}
{{- end -}}

{{/* Namespace metadata for the optional chart-managed namespace. */}}
{{- define "playwright.NamespaceSettings" -}}
kind: Namespace
metadata:
  name: {{ .root.Release.Namespace | quote }}
  labels:
    {{- include "playwright.labels" (dict "root" .root "component" "namespace") | nindent 4 }}
  {{- with .root.Values.namespace.annotations }}
  annotations:
    {{- toYaml . | nindent 4 }}
  {{- end }}
{{- end -}}

{{/* ConfigMap metadata shared by chart-managed configuration resources. */}}
{{- define "playwright.ConfigMapSettings" -}}
{{- $root := .root -}}
kind: ConfigMap
metadata:
  name: {{ .name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "playwright.labels" (dict "root" $root "component" .component) | nindent 4 }}
    {{- with .extraLabels }}
    {{- toYaml . | nindent 4 }}
    {{- end }}
{{- end -}}

{{/* Deployment metadata; pod selectors remain stable across upgrades. */}}
{{- define "playwright.DeploymentSettings" -}}
kind: Deployment
metadata:
  name: {{ .name | quote }}
  namespace: {{ .root.Release.Namespace | quote }}
  labels:
    {{- include "playwright.labels" . | nindent 4 }}
{{- end -}}

{{/* Immutable selector and shared Pod metadata/security defaults. */}}
{{- define "playwright.DeploymentSpecSettings" -}}
{{- $root := .root -}}
{{- $app := $root.Values.playwright -}}
{{- $component := .component -}}
selector:
  matchLabels:
    {{- include "playwright.selectorLabels" (dict "root" $root "component" $component) | nindent 4 }}
template:
  metadata:
    labels:
      {{- include "playwright.labels" (dict "root" $root "component" $component) | nindent 6 }}
  spec:
    automountServiceAccountToken: false
    enableServiceLinks: false
    terminationGracePeriodSeconds: {{ $app.terminationGracePeriodSeconds }}
    securityContext:
      runAsNonRoot: true
      runAsUser: 10001
      runAsGroup: 10001
      fsGroup: 10001
      fsGroupChangePolicy: OnRootMismatch
      seccompProfile:
        type: RuntimeDefault
{{- end -}}

{{/* ClusterIP Service metadata and selector for a browser component. */}}
{{- define "playwright.ServiceSettings" -}}
{{- $root := .root -}}
{{- $service := .service -}}
kind: Service
metadata:
  name: {{ $service.name | quote }}
  namespace: {{ $root.Release.Namespace | quote }}
  labels:
    {{- include "playwright.labels" (dict "root" $root "component" $service.component) | nindent 4 }}
spec:
  type: ClusterIP
  selector:
    {{- include "playwright.selectorLabels" (dict "root" $root "component" $service.selectorComponent) | nindent 4 }}
{{- end -}}

{{/* Service port mapping from the selected browser component to its container. */}}
{{- define "playwright.ServicePortsSettings" -}}
{{- $service := .service -}}
ports:
  - name: {{ $service.portName | quote }}
    port: {{ $service.port }}
    targetPort: {{ $service.targetPort }}
    protocol: TCP
{{- end -}}

{{/* Standard hardened container security context. */}}
{{- define "playwright.ContainerSecurityContext" -}}
runAsNonRoot: true
runAsUser: {{ .runAsUser }}
runAsGroup: {{ .runAsUser }}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities:
  drop:
    - ALL
{{- end -}}

{{/* Container requests and limits. */}}
{{- define "playwright.ContainerResources" -}}
resources:
  {{- toYaml .resources | nindent 2 }}
{{- end -}}

{{/* Startup, readiness, and liveness probes when configured. */}}
{{- define "playwright.ProbeSettings" -}}
{{- $config := .config -}}
{{- with $config.startupProbe }}
startupProbe:{{ toYaml . | nindent 2 }}
{{- end }}
{{- with $config.readinessProbe }}
readinessProbe:{{ toYaml . | nindent 2 }}
{{- end }}
{{- with $config.livenessProbe }}
livenessProbe:{{ toYaml . | nindent 2 }}
{{- end }}
{{- end -}}

{{/* CDP sidecar shared by headed and headless browser Deployments. */}}
{{- define "playwright.CdpProxyContainer" -}}
{{- $app := .app -}}
- name: {{ $app.cdpProxy.containerName | quote }}
  image: {{ include "playwright.imageName" $app.cdpProxy.image | quote }}
  imagePullPolicy: {{ $app.imagePullPolicy }}
  securityContext:
    {{- include "playwright.ContainerSecurityContext" (dict "runAsUser" 101) | nindent 4 }}
  ports:
    - name: cdp
      containerPort: {{ $app.cdpProxy.port }}
      protocol: TCP
  volumeMounts:
    - name: cdp-proxy-config
      mountPath: /etc/nginx/nginx.conf
      subPath: nginx.conf
      readOnly: true
    - name: {{ $app.volumes.cdpProxyTemporary.name }}
      mountPath: /tmp
  {{- include "playwright.ContainerResources" (dict "resources" $app.cdpProxy.resources) | nindent 2 }}
  {{- include "playwright.ProbeSettings" (dict "config" $app.cdpProxy) | nindent 2 }}
{{- end -}}

{{/* Tailscale Ingress resources are optional and always target ClusterIP Services. */}}
{{- define "playwright.tailscaleIngress" -}}
kind: Ingress
metadata:
  name: {{ .config.name | quote }}
  namespace: {{ .root.Release.Namespace | quote }}
  labels:
    {{- include "playwright.labels" (dict "root" .root "component" .config.component) | nindent 4 }}
  annotations:
    tailscale.com/hostname: {{ .config.hostname | quote }}
spec:
  ingressClassName: {{ .root.Values.tailscaleIngress.ingressClassName | quote }}
  rules:
    - host: {{ .config.hostname | quote }}
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: {{ .config.backend.serviceName | quote }}
                port:
                  number: {{ .config.backend.servicePort }}
  tls:
    - hosts:
        - {{ .config.hostname | quote }}
{{- end -}}
