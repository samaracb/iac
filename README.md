# Инфраструктура SamaraCB

Для каждого проекта в `terraform/` предусмотрены отдельный корневой модуль, lock-файл и state. Общие модули находятся в `terraform/modules/`.

## DNS samaracb.ru

[Записи зоны](terraform/samaracb.ru/records.json) → [корневой модуль](terraform/samaracb.ru/main.tf) → [модуль DNS](terraform/modules/dns-zone/main.tf). Terraform управляет A, AAAA, MX и TXT через `sport24ru/regru` 1.0.2. Хостинг сайта и почта остаются на Timeweb.

- [Перенос, настройка TTL и критерии приёмки](docs/dns.md)
- [Исходный снимок Timeweb](snapshots/dns/samaracb.ru-2026-12-20.zone)

### Проверка без доступа к REG.RU

В чистой копии репозитория запустите Terraform 1.17.3 из корня проекта. Проверка использует пустой локальный state и фиктивные реквизиты.

```bash
zone=terraform/samaracb.ru
terraform fmt -check -recursive "$zone" terraform/modules/dns-zone
terraform -chdir="$zone" init -input=false -lockfile=readonly
terraform -chdir="$zone" validate
TF_VAR_regru_username=offline TF_VAR_regru_password=offline \
  terraform -chdir="$zone" plan -input=false -refresh=false
```

PR в `master` требует успешных проверок `terraform` и `secrets`. До завершения переноса CI сравнивает наборы записей с исходным снимком. Python используется только для независимой сверки DNS. Автодеплой включается отдельно после приёмки.
