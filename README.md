# Инфраструктура SamaraCB

Для каждого проекта в `terraform/` предусмотрены отдельный корневой модуль, lock-файл и state. Общие модули находятся в `terraform/modules/`.

## DNS samaracb.ru

[Записи зоны](terraform/samaracb.ru/records.json) → [корневой модуль](terraform/samaracb.ru/main.tf) → [модуль DNS](terraform/modules/dns-zone/main.tf). Terraform управляет A, AAAA, MX и TXT через [samaracb/regru 1.0.3](https://github.com/samaracb/terraform-provider-regru/releases/tag/v1.0.3). Хостинг сайта и почта остаются на Timeweb.

- [Перенос, настройка TTL и критерии приёмки](docs/dns.md)
- [Исходный снимок Timeweb](snapshots/dns/samaracb.ru-2026-12-20.zone)

### Изменение зоны с ноутбука

Измените [records.json](terraform/samaracb.ru/records.json). Применяйте записи из актуальной проверенной `master` с действующим локальным state. Перед ручным применением убедитесь, что [автодеплой](docs/dns.md#автодеплой-после-приёмки) отключён и state не перенесён в S3. Для REG.API нужен разрешённый внешний IP. Пароль и рабочий state остаются на ноутбуке вне Git.

Запустите из корня репозитория в Bash на Linux x86_64 с curl, jq и sha256sum. При первом запуске после смены провайдера выполните [перенос привязки](docs/dns.md#смена-провайдера). Скрипт проверяет архив по SHA-256 и создаёт зеркало в каталоге проекта. Команды проверяют наличие рабочего state и показывают план. Если state потерян, восстановите его из резервной копии до применения.

```bash
(
  set +x
  set -eu
  umask 077
  unset TF_LOG TF_LOG_CORE TF_LOG_PROVIDER TF_LOG_PATH
  export TF_WORKSPACE=default
  zone=terraform/samaracb.ru
  auth="$HOME/.config/samaracb/regru.json"
  state="$HOME/.local/state/samaracb/samaracb.ru.tfstate"
  test -s "$state"
  TF_CLI_CONFIG_FILE=$("$zone/scripts/install-provider.sh")
  export TF_CLI_CONFIG_FILE
  TF_VAR_regru_username="$(jq -er .username "$auth")"
  TF_VAR_regru_password="$(jq -er .password "$auth")"
  export TF_VAR_regru_username TF_VAR_regru_password
  terraform -chdir="$zone" init -input=false -lockfile=readonly -backend-config="path=$state"
  terraform -chdir="$zone" plan -parallelism=1 -out="$state.tfplan"
  # Для применения после проверки плана выполните в этом же блоке
  # terraform -chdir="$zone" apply -parallelism=1 "$state.tfplan"
)
```

Применяйте все согласованные изменения зоны одним запуском Terraform. Параметр `-parallelism=1` ограничивает одновременные обращения к API. При частичном сбое сначала сверьте зону и state, импортируйте уже созданные наборы и подготовьте новый план. TTL задаётся отдельно через REG.API. После публикации повторите план и [сверьте ответы обоих NS](docs/dns.md#проверка-после-публикации).

### Проверка без доступа к REG.RU

В чистой копии репозитория запустите Terraform 1.17.3 из корня проекта. Проверка использует пустой локальный state и фиктивные реквизиты.

```bash
set -e
zone=terraform/samaracb.ru
TF_CLI_CONFIG_FILE=$("$zone/scripts/install-provider.sh")
export TF_CLI_CONFIG_FILE
terraform fmt -check -recursive "$zone" terraform/modules/dns-zone
terraform -chdir="$zone" init -input=false -lockfile=readonly
terraform -chdir="$zone" validate
TF_VAR_regru_username=offline TF_VAR_regru_password=offline \
  terraform -chdir="$zone" plan -input=false -refresh=false
```

Для `master` обязательны [проверки `terraform` и `secrets`](.github/workflows/terraform-check.yml). Python используется только для независимой сверки DNS.

## Адреса и сертификаты EdgeRunner

Опрос `go`, приёмник `sdr`, туннель `sdr-link` и панель `grafana-sdr` имеют собственные записи A. Общей записи для свободных имён основной зоны нет. [Конфигурация Flux](flux/landing/) сохраняет пространство имён `samaracb-landing` для шлюза SDR. Перед обновлением закреплённой ревизии проверьте, что `kubectl kustomize flux/landing` собирает только это пространство имён.

Для тестовых приложений действует запись A `*.dev.samaracb.ru`. Для нового приложения добавьте через Flux маршрут с точным именем и отдельный `Certificate` в пространстве имён приложения. Укажите это имя в `dnsNames`, задайте `issuerRef.kind: ClusterIssuer` и `issuerRef.name: letsencrypt-prod`. В маршруте используйте Secret из `spec.secretName`. Например, для `go.dev.samaracb.ru` это `go-dev-samaracb-tls` в `callsigns-dev`.

cert-manager выпускает и продлевает сертификаты в кластере. Оставьте доступным путь `/.well-known/acme-challenge/` на порту 80 для HTTP-01. После выдачи проверьте Ready и `status.renewalTime`, затем сертификат по имени сервера и ответ приложения снаружи. Незанятые имена Dev получают стандартный ответ Traefik. У самого `dev.samaracb.ru` адреса нет.
