# Инфраструктура SamaraCB

Здесь хранится инфраструктура Самарского дивизиона гражданской радиосвязи. Первый проект управляет DNS-записями `samaracb.ru` через Terraform. Хостинг сайта и почта остаются на Timeweb. Делегирование домена меняет владелец вручную.

| Задача | Где смотреть |
| --- | --- |
| Изменить адрес, MX, TXT или время кеширования | [Описание зоны](terraform/samaracb.ru/records.json) |
| Проверить ресурсы провайдера | [Модуль DNS](terraform/modules/dns-zone/main.tf) |
| Сверить исходные данные | [Снимок Timeweb от 20.12.2026](snapshots/dns/samaracb.ru-2026-12-20.zone) |
| Перенести зону и проверить публикацию | [Порядок переноса](docs/dns.md) |

## Независимый запуск Terraform

Каждый проект в `terraform/` имеет собственный корневой модуль, файл фиксации версий провайдеров и отдельный state. Общие модули находятся в `terraform/modules/`.

[Проект DNS](terraform/samaracb.ru/) содержит конфигурацию, скрипты и шаблон хранилища для одной зоны. Изменения соседних проектов не запускают её деплой. После установки зависимостей можно проверить план только этой зоны из корня репозитория.

```bash
.venv/bin/python terraform/samaracb.ru/scripts/zone.py plan
```

Команда использует локальные реквизиты REG.RU. Для проверки без доступа к аккаунту выполните `check`, как показано ниже.

## Проверки перед PR

Нужны Python 3.11+, Terraform 1.17.3 и доступ к Terraform Registry. Выполняйте команды из корня репозитория.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r terraform/samaracb.ru/scripts/requirements.txt
terraform fmt -check -recursive terraform/samaracb.ru terraform/modules/dns-zone
.venv/bin/python -m unittest discover -s terraform/samaracb.ru/scripts -v
.venv/bin/python terraform/samaracb.ru/scripts/zone.py check
.venv/bin/python terraform/samaracb.ru/scripts/verify.py snapshot
```

Если системный Python уже содержит dnspython 2.8.0, вместо установки через pip можно создать окружение командой `python3 -m venv --without-pip --system-site-packages .venv`.

Команда `check` запускает init, validate и plan со случайными тестовыми значениями и пустым временным state. Она сверяет план с описанием зоны. Рабочий пароль REG.RU для неё не нужен. Снимок хранит состояние на дату переноса. После миграции ожидаемые изменения рабочих записей могут отличаться от снимка.

Изменения проходят через PR в `master`. Для слияния нужны успешные проверки `terraform` и `secrets`. Автодеплой отключён до приёмки переноса и подготовки закрытого хранилища состояния.
