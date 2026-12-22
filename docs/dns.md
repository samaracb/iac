# Перенос samaracb.ru в REG.RU

Для повседневных изменений используйте [инструкцию для ноутбука](../README.md#изменение-зоны-с-ноутбука). Повторять первичное заполнение не нужно.

## Когда перенос завершён

- Родительская зона `.ru` делегирует домен на `ns1.reg.ru` и `ns2.reg.ru`. Нет DS, не соответствующей новой зоне.
- Оба NS отвечают авторитетно и отдают все 12 записей из [снимка](../snapshots/dns/samaracb.ru-2026-12-20.zone). TTL записей равен 600 секундам, отрицательных ответов — 300. Проверяются оба MX с приоритетами 10 и 20, SPF для корня и www, полный DKIM и DMARC.
- В REG.API доступно управление зоной. Все 10 наборов записей учтены в рабочем state Terraform. Повторный полный `terraform plan -detailed-exitcode` с обновлением данных завершается с кодом 0.
- Независимые публичные резолверы возвращают новые NS и ожидаемые A, AAAA, MX и TXT. Если ещё видны старые NS, дождаться обновления кешей и проверить повторно. Проверить HTTPS на обоих именах и работу почты.

## До переключения

Сверить файлы на ревью и получить отдельное согласие владельца. Проверить срок регистрации, доступность смены NS и DNSSEC. Служебные записи NS и SOA создаёт REG.RU. Не отключать старую зону минимум четверо суток после публикации нового делегирования — TTL делегирования при проверке составлял 345600 секунд.

Единственная зависимость для сравнения DNS — dnspython. Запускать команды из корня репозитория с Python 3.11+.

```bash
zone=terraform/samaracb.ru
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r "$zone/scripts/requirements.txt"
.venv/bin/python "$zone/scripts/verify.py" snapshot
.venv/bin/python "$zone/scripts/verify.py" timeweb
dig @a.dns.ripn.net samaracb.ru NS +norecurse
dig @a.dns.ripn.net samaracb.ru DS +norecurse
```

## Первичное заполнение

Использовать проверенную конфигурацию. По согласованию с владельцем назначить оба NS REG.RU через кабинет или [domain/update_nss](https://www.reg.ru/reseller/api2doc#domain_update_nss). Дождаться успешного [zone/nop](https://www.reg.ru/reseller/api2doc#zone_nop) именно для домена. До смены NS возможен ответ `DOMAIN_IS_NOT_USE_REGRU_NSS` даже при верхнеуровневом `success`.

В [настройках API](https://www.reg.ru/user/account/settings/api/) требуется разрешённый исходящий IP и отдельный пароль. Локальный JSON с полями `username` и `password` хранить вне Git с режимом 0600. Не включать трассировку запросов и TF_LOG с рабочими реквизитами.

При переносе использовали те же переменные и локальный backend, что и в [README](../README.md#изменение-зоны-с-ноутбука). Каталог state создали заранее с правами 0700. Сам state впервые появился при импорте.

1. Получить записи через `zone/get_resource_records`. Проверить ответ для `samaracb.ru`. При посторонней записи или конфликте остановиться и сверить значения. Не очищать зону.
2. Импортировать существующие наборы, отсутствующие в state. Например, для A корня выполнить `terraform -chdir="$zone" import 'module.dns.regru_dns_a_record.this["@"]' 'samaracb.ru/@'`. Сохранить резервную копию state и сверить полный план. При переносе в REG.RU уже были две устаревшие A-записи для корня и `www`. Обе импортировали и обновили до адреса из снимка Timeweb. Остальные восемь наборов создали.
3. Подготовить полный план всех недостающих наборов, проверить его и применить одним запуском по [инструкции](../README.md#изменение-зоны-с-ноутбука). При частичном сбое сверить состояние с REG.API и импортировать уже созданные наборы до нового планирования.
4. Сверить записи через API. Если TTL отличаются от `records.json`, отдельно вызвать [zone/update_soa](https://www.reg.ru/reseller/api2doc#zone_update_soa) для этой зоны с `ttl=600` и `minimum_ttl=300`. Проверить результат для домена. В используемом провайдере нет управления TTL. Повторять вызов только при изменении этих параметров.

## Смена провайдера

При переходе с `sport24ru/regru` на [исправленный форк](https://github.com/samaracb/terraform-provider-regru) один раз замените привязку в уже инициализированном рабочем состоянии. Для нового пустого состояния этот шаг пропускают. Схема ресурсов и ID сохраняются.

В проверенной master до изменения записей сохраните резервную копию state вне Git. Убедитесь, что в локальном backend выбран существующий файл и все ресурсы на месте. В окружении из [README](../README.md#изменение-зоны-с-ноутбука) выполните до обычного `init` следующие команды.

```bash
test "$(jq -r '.backend.config.path' "$zone/.terraform/terraform.tfstate")" = "$state"
terraform -chdir="$zone" state list
terraform -chdir="$zone" state replace-provider registry.terraform.io/sport24ru/regru registry.terraform.io/samaracb/regru
```

Сверьте перечень и ID с копией. Выполните `init` с локальным зеркалом и `-lockfile=readonly`. Для прежних записей полный план с `-detailed-exitcode` должен вернуть 0. При расхождениях выясните причину до применения. Поставляемая сборка предназначена для Linux x86_64. При обновлении провайдера проверьте исходники и сборку, обновите версию и SHA-256 в установщике, версии обоих модулей и файл зависимостей через `terraform providers lock -fs-mirror=.terraform/mirror -platform=linux_amd64` из каталога зоны.

## Проверка после публикации

Повторить локальный план с `-detailed-exitcode`. Код 0 означает отсутствие изменений. Для проверки DNS реквизиты REG.API не нужны. При первом запуске подготовить окружение Python из раздела «До переключения».

```bash
zone=terraform/samaracb.ru
.venv/bin/python "$zone/scripts/verify.py" regru
dig @a.dns.ripn.net samaracb.ru NS +norecurse
for resolver in 1.1.1.1 8.8.8.8; do dig @"$resolver" samaracb.ru NS +short; done
```

При сбое сначала восстановить записи на REG.RU. Для возврата служат `ns1.timeweb.ru`, `ns2.timeweb.ru`, `ns3.timeweb.org`, `ns4.timeweb.org`.

## Автодеплой после приёмки

[Workflow](../.github/workflows/terraform-deploy.yml) отключён до готовности закрытого хранилища и изолированного Linux runner с постоянным IP, Python, jq и AWS CLI. Доступ runner ограничить доверенным workflow. Публичные PR проверяются на GitHub-hosted runners без секретов.

1. После приёмки установить переменную репозитория `DNS_MIGRATED=true`. Она отключит сверку последующих изменений с историческим снимком.
2. Подготовить закрытый S3 bucket с запретом публичного доступа, шифрованием, версиями и блокировкой. Остановить локальные применения и сохранить резервную копию state. В рабочем каталоге, где инициализирован локальный backend, скопировать `s3.tf.example` в `backend_override.tf` и выполнить `terraform init -migrate-state -lockfile=readonly -backend-config="bucket=$DNS_STATE_BUCKET" -backend-config="region=$AWS_REGION"`. Сверить state и пустой план. Не применять старую локальную копию.
3. В окружении `dns-production` с доступом только из защищённой `master` задать переменную `AWS_REGION` и секреты `DNS_STATE_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `REGRU_USERNAME`, `REGRU_PASSWORD`. Ограничить права хранилища чтением статуса версий и списка нужного префикса, чтением и записью state и управлением его блокировкой.
4. Указать метку runner в переменной репозитория `DNS_RUNNER`, установить `DNS_DEPLOY_ENABLED=true`. Сначала выполнить ручной запуск из master с пустым планом. Далее изменения зоны, её модуля или workflow в master запускают деплой. Удаления и замены ресурсов заблокированы.
