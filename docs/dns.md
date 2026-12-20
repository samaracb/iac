# Перенос samaracb.ru в REG.RU

## Зафиксированное состояние

20 декабря 2026 года четыре сервера Timeweb вернули одинаковые 12 записей. Серийный номер SOA — `2026112201`, TTL записей — 600 секунд, отрицательного ответа — 300 секунд. На момент проверки DS у родителя отсутствовала. [Файл BIND](../snapshots/dns/samaracb.ru-2026-12-20.zone) содержит только переносимые записи. NS и SOA создаёт целевой провайдер.

Записи для корня и www включают по одному A, AAAA и SPF, а также два MX с приоритетами 10 и 20. Ещё два TXT задают DKIM и DMARC. Два MX одного имени образуют один ресурс Terraform. Итоговый первый план для пустого state содержит 10 ресурсов.

## Проверки без изменения DNS

В [настройках API](https://www.reg.ru/user/account/settings/api/) задайте альтернативный пароль и разрешите исходящий IPv4 исполнителя. Ограничение относится ко всему API аккаунта. При смене адреса за NAT удалите старое разрешение. [Условия доступа REG.API](https://www.reg.ru/reseller/api2doc#common_auth).

Локальный скрипт читает JSON с полями `username` и `password` из `~/.config/samaracb/regru.json`, права файла 0600. Не используйте основной пароль. Входные переменные Terraform объявлены sensitive и ephemeral. [Провайдер 1.0.2](https://github.com/sport24ru/terraform-provider-regru/blob/v1.0.2/client/client.go) пишет параметры запросов в DEBUG. Скрипт исключает переменные трассировки. Не запускайте его с диагностическим выводом окружения.

После [установки зависимостей](../README.md) выполните из корня проекта команды ниже.

```bash
.venv/bin/python terraform/samaracb.ru/scripts/verify.py timeweb
.venv/bin/python terraform/samaracb.ru/scripts/zone.py probe
.venv/bin/python terraform/samaracb.ru/scripts/zone.py plan
```

При внешних NS [zone/nop](https://www.reg.ru/reseller/api2doc#zone_nop) и чтение записей вернули для домена `DOMAIN_IS_NOT_USE_REGRU_NSS`. В этом случае probe завершится с ненулевым кодом. Успешный план с пустым state показывает ожидаемые добавления. Возможность записи проверяется отдельно.

## Первый перенос

1. Получить ревью всех файлов и отдельное согласие владельца. Сверить Timeweb повторно, проверить срок регистрации, доступность изменения NS, идентификацию и отсутствие неожиданной DS в .ru. Если данные изменились, остановиться и согласовать актуальную конфигурацию.
2. Владелец назначает `ns1.reg.ru` и `ns2.reg.ru` в кабинете. Дождаться успешного `probe` по домену.
3. Выполнить один локальный перенос из проверенной версии. Команды ниже меняют записи только на шаге migrate.

```bash
.venv/bin/python terraform/samaracb.ru/scripts/zone.py probe
.venv/bin/python terraform/samaracb.ru/scripts/zone.py migrate
.venv/bin/python terraform/samaracb.ru/scripts/verify.py regru
.venv/bin/python terraform/samaracb.ru/scripts/zone.py plan
```

Скрипт сверяет записи, импортирует совпадающие наборы по идентификатору `зона/имя` и разрешает только добавления при первичном переносе. Пример частичного набора — один из двух MX уже есть. При конфликте с парковкой или лишней записью остановиться, сверить её в кабинете и согласовать замену. При обрыве повторить probe и migrate после сверки фактического состояния. Не удалять state вручную.

Используется временный план, `-parallelism=1` и локальный state в `~/.local/state/samaracb/samaracb.ru.tfstate`. После применения скрипт повторно читает API, отправляет [zone/update_soa](https://www.reg.ru/reseller/api2doc#zone_update_soa) с ttl и minimum_ttl из records.json и требует пустой план. Пока обновления публикуются, повторите verify для обоих NS. Отдельно проверить делегирование у родителя, HTTPS основного сайта и www, входящую и исходящую почту.

При сбое в первую очередь исправить записи в REG.RU. Для возврата сохранить действующую зону и назначить `ns1.timeweb.ru`, `ns2.timeweb.ru`, `ns3.timeweb.org`, `ns4.timeweb.org`. Кеши делегирования могут обновляться дольше суток.

## Автоматизация после приёмки

[Проверки PR](../.github/workflows/terraform-check.yml) работают без рабочих секретов. [Деплой](../.github/workflows/terraform-deploy.yml) по умолчанию выключен. Для включения нужны следующие действия.

1. Установить переменную репозитория `DNS_MIGRATED=true` после приёмки. Сравнение новых PR с историческим снимком отключится. Проверка соответствия плана текущему records.json останется.
2. Выделить изолированный одноразовый Linux runner с постоянным исходящим IP, Python 3.11+, venv и AWS CLI. Разрешить адрес в REG.API. Указать метку в переменной `DNS_RUNNER`. Использовать исполнителя, доступного только доверенному workflow из master. Не подключать постоянный сервер с ключами к произвольным заданиям публичного репозитория.
3. Для удалённого состояния предусмотрен [backend S3](https://developer.hashicorp.com/terraform/language/backend/s3). Подготовить закрытый bucket с запретом публичного доступа, шифрованием и версионированием. Ограничить права чтением версии bucket и списка нужного префикса, чтением и записью state и управлением его .tflock. Данные доступа передавать через защищённое окружение, не через параметры backend.
4. На время миграции исключить другие запуски. Сохранить резервную копию локального state в закрытом каталоге. В том же рабочем каталоге, где выполнен migrate, установить переменные AWS и выполнить следующий перенос. Подтвердить копирование только после проверки источника и назначения.

```bash
umask 077
cp terraform/samaracb.ru/s3.tf.example terraform/samaracb.ru/backend_override.tf
terraform -chdir=terraform/samaracb.ru init -migrate-state -lockfile=readonly \
  -backend-config="bucket=$DNS_STATE_BUCKET" -backend-config="region=$AWS_REGION"
terraform -chdir=terraform/samaracb.ru state list
```

5. Сверить все 10 адресов ресурсов в новом state. Прекратить применение из старого локального state. В окружении `dns-production` задать переменную `AWS_REGION` и секреты `DNS_STATE_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `REGRU_USERNAME`, `REGRU_PASSWORD`. Запретить доступ из других веток.
6. Установить переменную репозитория `DNS_DEPLOY_ENABLED=true`. Вручную запустить первый workflow из защищённой master на неизменной конфигурации и проверить пустой план. После этого деплой из master запускают изменения в `terraform/samaracb.ru/`, общем модуле `terraform/modules/dns-zone/` или самом workflow деплоя. Удаления ресурсов и замены заблокированы. При ошибке отключить DNS_DEPLOY_ENABLED и сверить состояние.

Скрипт не публикует планы и состояние в артефактах Actions. Публичный репозиторий не содержит реквизитов облака, персональных IP и данных учётной записи.
