# PostgreSQL infrastructure for lab6

Этот каталог имитирует отдельный репозиторий инфраструктуры. Приложение не содержит манифестов PostgreSQL в `k8s/kustomization` и `k8s/helm`; оно получает строку подключения через `DATABASE_URL`.

## Контракт для приложения

Dev:

```text
DATABASE_URL=postgresql://casino:casino_dev_password@postgres.lab6-casino-dev.svc.cluster.local:5432/casino
```

Prod-style:

```text
DATABASE_URL=postgresql://casino:<password>@postgres-0.postgres.lab6-casino-infra.svc.cluster.local:5432/casino
```

## Kustomize

```bash
kubectl apply -k infra/postgres/k8s/kustomization/overlays/dev
kubectl get pods,pvc -n lab6-casino-dev -l app.kubernetes.io/name=postgres
```

## Helm

```bash
helm upgrade --install casino-postgres ./infra/postgres/k8s/helm/postgres-infra \
  --namespace lab6-casino-dev --create-namespace \
  -f ./infra/postgres/k8s/helm/postgres-infra/values-dev.yaml
```
