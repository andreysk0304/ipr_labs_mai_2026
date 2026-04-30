# Lab7 observability

## Локальный сценарий

В одном терминале запустите приложение:

```bash
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:14318 \
OTEL_SERVICE_NAME=casino-simulation \
python -m src.server
```

Во втором терминале поднимите стек:

```bash
cd observability
docker compose up -d
```

Проверки:

```bash
curl http://localhost:8080/health
curl "http://localhost:8080/run?steps=5&seed=42"
curl http://localhost:8080/metrics
```

Интерфейсы:

- Prometheus: <http://localhost:19090>, Targets должны показывать `casino-simulation-local` в статусе `UP`.
- Grafana: <http://localhost:13001>, логин `admin`, пароль `admin`, папка дашбордов `Lab7`.
- Tempo: datasource `Tempo` в Grafana Explore.

## Kubernetes

Prometheus Operator ставится через Helm chart `kube-prometheus-stack`:

```bash
kubectl apply -f observability/k8s/namespace.yaml
kubectl apply -f observability/k8s/tempo.yaml

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm upgrade --install kube-prometheus-stack prometheus-community/kube-prometheus-stack \
  --namespace observability \
  -f observability/k8s/kube-prometheus-stack-values.yaml

kubectl apply -f observability/k8s/servicemonitor.yaml
kubectl apply -k k8s/kustomization/overlays/dev
```

Приложение в dev overlay отправляет OTLP на `http://tempo.observability.svc.cluster.local:4318`.

## Скриншоты для отчёта

Результаты проверки сохранены в `docs/screenshots/lab7/`:

Prometheus Targets с job приложения в статусе UP:

![Prometheus targets](../docs/screenshots/lab7/prometheus-targets.png)

Дашборд Casino Simulation Lab7 в Grafana:

![Grafana dashboard](../docs/screenshots/lab7/grafana-dashboard.png)

Grafana Explore -> Tempo с trace после запроса `/run`:

![Tempo trace](../docs/screenshots/lab7/tempo-trace.png)
