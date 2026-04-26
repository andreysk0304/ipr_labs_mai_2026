# Лабораторная работа №5. Kubernetes

Проект разворачивает приложение из лабораторной №4 в Kubernetes. Исходная CLI-симуляция обёрнута в небольшой HTTP-сервис, чтобы её можно было проверить через `Service`, probes и `curl`.

## Локальная проверка

```bash
python -m src.server
curl http://localhost:8080/health
curl "http://localhost:8080/run?steps=3&seed=42"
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
