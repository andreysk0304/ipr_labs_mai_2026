# Лабораторные работы 5-7. Ветка lab7

Эта ветка закрывает лабораторную №7 поверх результатов лабораторных №5-6. Проект разворачивает приложение из лабораторной №4 в Kubernetes, содержит Kustomize/Helm и отдельный каталог инфраструктуры PostgreSQL, а также добавляет observability: `/metrics`, Prometheus, Grafana и Tempo.

## Локальная проверка

```bash
python -m src.server
curl http://localhost:8080/health
curl "http://localhost:8080/run?steps=3&seed=42"
curl http://localhost:8080/metrics
```

## Сборка Docker-образа

```bash
docker build -t casino-simulation:1.0 .
```

Для Docker Desktop Kubernetes локальный образ доступен кластеру напрямую, поэтому в манифесте используется `imagePullPolicy: IfNotPresent`.

Если Docker Hub временно недоступен, можно собрать образ от уже имеющегося локального Python-образа:

```bash
docker build --build-arg PYTHON_IMAGE=<local-python-image>:<tag> -t casino-simulation:1.0 .
```

Если образ публикуется в GitLab Container Registry после лабораторной №4, замените `image` в `k8s/manifests/deployment.yaml` на полный путь вида:

```text
registry.gitlab.mai.ru/group/project/casino-simulation:main
```

Для приватного registry создайте pull-secret и добавьте его в `spec.template.spec.imagePullSecrets`.

## Деплой в Kubernetes

```bash
kubectl apply -f k8s/manifests/namespace.yaml
kubectl create secret generic casino-secret \
  --from-literal=API_KEY=local-demo-key \
  -n lab5-casino
kubectl apply -f k8s/manifests/
```

Секрет создаётся командой, чтобы не хранить чувствительные значения в Git. Пример структуры есть в `k8s/secret.example.yaml`.

## Проверка

```bash
kubectl get pods,svc -n lab5-casino
kubectl logs -n lab5-casino deploy/casino-simulation
curl http://localhost:30080/health
curl "http://localhost:30080/run?steps=3&seed=42"
```

Основной внешний доступ в Docker Desktop сделан через `NodePort`:

```text
http://localhost:30080
```

## Лабораторная №6: Kustomize

Инфраструктура PostgreSQL находится отдельно от приложения:

```bash
kubectl apply -k infra/postgres/k8s/kustomization/overlays/dev
kubectl get pods,pvc -n lab6-casino-dev -l app.kubernetes.io/name=postgres
```

Приложение:

```bash
kubectl apply -k k8s/kustomization/overlays/dev
kubectl rollout status deployment/casino-simulation -n lab6-casino-dev
curl http://localhost:30081/health
```

В `k8s/kustomization` нет манифестов PostgreSQL; приложение получает `DATABASE_URL` через `Secret`.

## Лабораторная №6: Helm

Инфраструктура:

```bash
helm upgrade --install casino-postgres ./infra/postgres/k8s/helm/postgres-infra \
  --namespace lab6-casino-dev --create-namespace \
  -f ./infra/postgres/k8s/helm/postgres-infra/values-dev.yaml
```

Приложение:

```bash
helm upgrade --install casino-app ./k8s/helm/casino-simulation \
  --namespace lab6-casino-dev --create-namespace \
  -f ./k8s/helm/casino-simulation/values-dev.yaml
```

Проверка шаблонов без установки:

```bash
kubectl kustomize k8s/kustomization/overlays/dev
helm template casino-app ./k8s/helm/casino-simulation -f ./k8s/helm/casino-simulation/values-dev.yaml
helm template casino-postgres ./infra/postgres/k8s/helm/postgres-infra -f ./infra/postgres/k8s/helm/postgres-infra/values-dev.yaml
```

## Масштабирование и обновление

```bash
kubectl scale deployment casino-simulation --replicas=3 -n lab5-casino
kubectl get pods -n lab5-casino

docker build -t casino-simulation:2.0 .
kubectl set image deployment/casino-simulation casino-simulation=casino-simulation:2.0 -n lab5-casino
kubectl rollout status deployment/casino-simulation -n lab5-casino
kubectl rollout undo deployment/casino-simulation -n lab5-casino
```

## Дополнительные задания

Опциональные манифесты лежат в `k8s/optional`:

- `hpa.yaml` - Horizontal Pod Autoscaler, требует metrics-server.
- `ingress.yaml` - Ingress, требует установленный Ingress Controller.

Применять их стоит отдельно после настройки соответствующей инфраструктуры.

## Лабораторная №7: Observability

Локальный стек наблюдаемости лежит в `observability/`:

```bash
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:14318 \
OTEL_SERVICE_NAME=casino-simulation \
python -m src.server

cd observability
docker compose up -d
```

После запросов:

```bash
curl "http://localhost:8080/run?steps=5&seed=42"
curl http://localhost:8080/metrics
```

Проверки:

- Prometheus: `http://localhost:19090`, target `casino-simulation-local` должен быть `UP`.
- Grafana: `http://localhost:13001`, логин `admin`, пароль `admin`, dashboard `Casino Simulation Lab7`.
- Tempo: Grafana Explore -> datasource `Tempo`, после запросов к API должны появляться traces.

Скриншоты проверки:

![Prometheus targets](docs/screenshots/lab7/prometheus-targets.png)

![Grafana dashboard](docs/screenshots/lab7/grafana-dashboard.png)

![Tempo trace](docs/screenshots/lab7/tempo-trace.png)

Kubernetes-часть observability:

```bash
kubectl apply -f observability/k8s/namespace.yaml
kubectl apply -f observability/k8s/tempo.yaml
kubectl apply -f observability/k8s/servicemonitor.yaml
```

Helm values для `kube-prometheus-stack` находятся в `observability/k8s/kube-prometheus-stack-values.yaml`.
