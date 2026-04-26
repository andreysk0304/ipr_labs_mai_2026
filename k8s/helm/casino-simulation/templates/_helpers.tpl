{{- define "casino-simulation.name" -}}
{{- .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "casino-simulation.labels" -}}
app.kubernetes.io/name: {{ include "casino-simulation.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/part-of: lab6
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end -}}
