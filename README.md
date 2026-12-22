# Инфраструктура SamaraCB

Для каждого проекта в `terraform/` предусмотрены отдельный корневой модуль, lock-файл и state. Общие модули находятся в `terraform/modules/`.

## DNS samaracb.ru

[Записи зоны](terraform/samaracb.ru/records.json) → [корневой модуль](terraform/samaracb.ru/main.tf) → [модуль DNS](terraform/modules/dns-zone/main.tf). Terraform управляет A, AAAA, MX и TXT через [samaracb/regru 1.0.3](https://github.com/samaracb/terraform-provider-regru/releases/tag/v1.0.3). Хостинг сайта и почта остаются на Timeweb.

- [Перенос, настройка TTL и критерии приёмки](docs/dns.md)
- [Исходный снимок Timeweb](snapshots/dns/samaracb.ru-2026-12-20.zone)

### Изменение зоны с ноутбука

Измените [records.json](terraform/samaracb.ru/records.json) через PR. После слияния обновите локальную `master`. GitHub Actions проверяет изменения, автодеплой отключён. Для REG.API нужен разрешённый внешний IP. Пароль и рабочий state остаются на ноутбуке вне Git.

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

PR в `master` требует успешных проверок `terraform` и `secrets`. Python используется только для независимой сверки DNS.

## Страница для поддоменов

Запись `*.samaracb.ru` направляет свободные имена на EdgeRunner. Явные записи, включая `www`, сохраняют свои адреса. [Приложение](flux/landing/) обслуживает поддомены вида `имя.samaracb.ru` по HTTP и HTTPS без перенаправления. Сертификат покрывает один уровень. Более приоритетные маршруты Traefik могут обслуживать отдельные имена.

Проверка сборки — `kubectl kustomize flux/landing`. После слияния укажите проверенный SHA в источнике Flux на EdgeRunner. Содержимое страницы хранится в [index.html](flux/landing/index.html). Исходный снимок Timeweb содержит 12 записей. Проверка REG.RU дополнительно учитывает новые записи из Terraform.

### Сертификат

На ноутбуке [lego](https://go-acme.github.io/lego/dns/regru/) 5.10.3 проверяет домен через DNS-01. Для временного TXT используется локальный пароль REG.API. В кластер передаются только сертификат и его закрытый ключ в Secret `samaracb-wildcard-tls` пространства `samaracb-landing`. Файлы ключей и учётной записи остаются вне Git.

По [данным REG.RU](https://help.reg.ru/support/dns-servery-i-nastroyka-zony/dopolnitelnyye-vozmozhnosti/premium-dns), без Premium DNS обновление зоны занимает не менее часа. При продлении `lego` проверяет публикацию TXT каждые 15 секунд и ждёт до 2 часов. Служба systemd отводит на весь запуск 2 часа 30 минут, включая выпуск и доставку сертификата в кластер.

Для установки проверенной версии [скрипта и таймера](tls/) нужны работающий доступ к EdgeRunner через kubectl, jq и бинарный файл lego в закрытом каталоге `$HOME/.local/share/samaracb/lego/`. Первый выпуск регистрирует учётную запись в Let's Encrypt с принятием [условий центра сертификации](https://letsencrypt.org/repository/).

```bash
install -m 700 tls/renew.sh "$HOME/.local/share/samaracb/lego/renew.sh"
install -Dm 644 -t "$HOME/.config/systemd/user" tls/samaracb-tls.{service,timer}
systemctl --user daemon-reload
systemctl --user start samaracb-tls.service
systemctl --user enable --now samaracb-tls.timer
```

Таймер запускается ежедневно и наверстывает пропущенный запуск при входе пользователя. Для продления ноутбук должен периодически выходить в сеть с разрешённого IP и иметь доступ к кластеру. Проверка — `systemctl --user status samaracb-tls.service samaracb-tls.timer`.
