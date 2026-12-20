#!/usr/bin/env python3
"""Operate only the DNS records and SOA timers of samaracb.ru."""
import argparse
import http.client
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote_plus, urlencode

ZONE = "samaracb.ru"
ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "terraform/zones" / ZONE
CONFIG = json.loads((WORK / "records.json").read_text())
PRIVATE = Path.home() / ".config/samaracb/regru.json"
STATE = Path.home() / ".local/state/samaracb/samaracb.ru.tfstate"
TYPES = {"A", "AAAA", "MX", "TXT"}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def credentials():
    if os.getenv("GITHUB_ACTIONS") == "true":
        return {key: os.environ["REGRU_" + key.upper()] for key in ("username", "password")}
    with PRIVATE.open() as file:
        info = os.fstat(file.fileno())
        require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600,
                "Проверьте владельца и режим 0600 файла REG.API")
        data = json.load(file)
    return {key: data[key] for key in ("username", "password")}


def domain_result(method, response):
    def success(item):
        if item.get("result") != "success":
            code = str(item.get("error_code", "UNKNOWN"))
            raise RuntimeError(f"{method}: " + (code if re.fullmatch("[A-Z0-9_]+", code) else "ERROR"))
    success(response)
    if method == "user/nop":
        return {}
    rows = response["answer"]["domains"]
    require(len(rows) == 1 and rows[0]["dname"] == ZONE, f"{method}: неожиданный домен")
    row = rows[0]
    # get_nss can omit result on success. Zone methods report errors per domain.
    if method != "domain/get_nss" or "result" in row or "error_code" in row:
        success(row)
    return row


def request(auth, method, **params):
    fields = dict(auth, output_format="json", output_content_type="plain", show_input_params=0)
    if method != "user/nop":
        fields["domain_name"] = ZONE
    conn = http.client.HTTPSConnection("api.reg.ru", timeout=20)
    try:
        conn.request("POST", "/api/regru2/" + method, urlencode(fields | params),
                     {"Content-Type": "application/x-www-form-urlencoded"})
        res = conn.getresponse()
        require(res.status == 200, f"{method}: HTTP {res.status}")
        return domain_result(method, json.load(res))
    finally:
        conn.close()


def probe(auth):
    request(auth, "user/nop")
    print("user/nop OK")
    ns = request(auth, "domain/get_nss")["nss"]
    print("domain/get_nss", ", ".join(sorted(set(re.findall(
        r"ns\d+\.(?:timeweb\.(?:ru|org)|reg\.ru)", str(ns))))))
    errors = []
    for method in ("zone/nop", "zone/get_resource_records"):
        try:
            row = request(auth, method)
            print(method, "OK", len(row["rrs"]) if "rrs" in row else "")
        except RuntimeError as err:
            errors.append(str(err))
    require(not errors, "\n".join(errors))


def flatten(sets):
    """Expand Terraform sets into individual, comparable records."""
    require(set(sets) == TYPES, "Ожидаются A, AAAA, TXT и MX")
    rows = []
    for kind, names in sets.items():
        for name, items in names.items():
            require(items and re.fullmatch(r"@|[a-z0-9_.-]+", name), "Пустой набор или неверное имя")
            for item in items:
                if kind == "MX":
                    require(item["servers"], "Пустой набор MX")
                    for host in item["servers"]:
                        rows.append((name, kind, item["priority"], host.rstrip(".")))
                else:
                    rows.append((name, kind, 0, item))
    require(len(rows) == len(set(rows)), "Дублирующиеся записи")
    return set(rows)


def live_records(row):
    result = set()
    for rr in row["rrs"]:
        kind, host, value = rr["rectype"], rr["subname"], rr["content"]
        if kind == "MX":
            result.add((host, kind, int(rr["prio"]), value.rstrip(".")))
        elif kind not in {"NS", "SOA"} or host != "@":
            result.add((host, kind, 0, value))
    return result


def import_list(wanted, actual, managed):
    # Refuse to silently replace parking, mail or unrelated records during takeover.
    require(not actual - wanted, "В REG.RU есть посторонние или конфликтующие записи. Нужна сверка.")
    for host, kind in sorted({r[:2] for r in actual}):
        addr = f'module.dns.regru_dns_{kind.lower()}_record.this[{json.dumps(host)}]'
        if addr not in managed:
            yield addr, f"{ZONE}/{host}"


def planned_records(plan):
    sets = {kind: {} for kind in TYPES}
    modules = plan["planned_values"]["root_module"]["child_modules"]
    require(len(modules) == 1 and modules[0]["address"] == "module.dns", "Неожиданный модуль")
    for item in modules[0]["resources"]:
        values = item["values"]
        kind = item["type"].split("_")[2].upper()
        require(values["zone"] == ZONE and kind in TYPES, "Неожиданный ресурс")
        sets[kind][values["name"]] = values["record" if kind == "MX" else "records"]
    return flatten(sets)


def check_changes(plan, initial):
    for change in plan.get("resource_changes", []):
        diff = change["change"]
        require(re.fullmatch(r'module\.dns\.regru_dns_(?:a|aaaa|txt|mx)_record\.this\["[@a-z0-9_.-]+"\]',
                             change["address"]), "Непредусмотренный ресурс")
        require(diff["actions"] in (["create"], ["no-op"], ["update"]), "Удаления и замены заблокированы")
        if initial and diff["actions"] == ["update"]:
            old, new = diff["before"], diff["after"]
            require(old["zone"] == new["zone"] == ZONE and old["name"] == new["name"],
                    "Смена имени при переносе запрещена")
            def contents(record):
                if "record" in record:
                    return {(group["priority"], s) for group in record["record"] for s in group["servers"]}
                return set(record["records"])
            require(contents(old) <= contents(new), "Потеря существующей записи при переносе")


def terraform(auth, *args, quiet=False):
    # v1.0.2 writes encoded request parameters at DEBUG. Never enable provider tracing.
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("TF_LOG", "TF_CLI_ARGS", "TF_VAR_", "REGRU_"))}
    env.update(TF_VAR_regru_username=auth["username"], TF_VAR_regru_password=auth["password"],
               CHECKPOINT_DISABLE="1", TF_IN_AUTOMATION="1", TF_INPUT="0")
    result = subprocess.run(["terraform", *args], cwd=WORK, env=env, capture_output=True, timeout=600)
    output = result.stdout + result.stderr
    for secret in auth.values():
        require(secret and secret.encode() not in output and quote_plus(secret).encode() not in output,
                "Вывод Terraform заблокирован из-за наличия реквизитов")
    if result.returncode:
        # Do not publish arbitrary API responses in public CI logs.
        if os.getenv("GITHUB_ACTIONS") != "true":
            print(result.stderr.decode(errors="replace")[-1700:], file=sys.stderr)
        raise RuntimeError(f"terraform {args[0]}: код {result.returncode}")
    if not quiet:
        print(result.stdout.decode(), end="")
    return result.stdout


def run(action):
    offline = action == "check"
    require(not (WORK / "backend_override.tf").exists() or action == "deploy", "Обнаружена подмена backend")
    auth = ({"username": "offline-" + secrets.token_hex(12), "password": secrets.token_hex(24)}
            if offline else credentials())
    if action == "probe":
        return probe(auth)
    desired = flatten(CONFIG["sets"])
    with tempfile.TemporaryDirectory() as tmp:
        if offline:
            # Separate metadata and an empty backend, even on a workstation with live state.
            os.environ["TF_DATA_DIR"] = str(Path(tmp) / "data")
            state = Path(tmp) / "empty.tfstate"
        elif action == "deploy":
            require(os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("GITHUB_REF") == "refs/heads/master"
                    and os.getenv("GITHUB_REPOSITORY") == "samaracb/iac" and os.getenv("DNS_DEPLOY_ENABLED") == "true",
                    "Деплой разрешён только из защищённой master")
            require((WORK / "backend_override.tf").read_bytes() == (ROOT / "terraform/backends/s3.tf.example").read_bytes(),
                    "Не выбран защищённый S3 backend")
            state = None
        else:
            require(os.getenv("GITHUB_ACTIONS") != "true", "Первый перенос выполняется локально")
            STATE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            state = STATE
        backend = [f"-backend-config=path={state}"] if state else [
            "-backend-config=bucket=" + os.environ["DNS_STATE_BUCKET"],
            "-backend-config=region=" + os.environ["AWS_REGION"],
        ]
        terraform(auth, "init", "-reconfigure", "-lockfile=readonly", *backend, "-no-color")
        terraform(auth, "validate", "-no-color")
        if action in ("migrate", "deploy"):
            request(auth, "zone/nop")
            current = live_records(request(auth, "zone/get_resource_records"))
            managed = terraform(auth, "state", "list", quiet=True).decode().splitlines() if (
                state is None or state.exists()) else []
            if action == "migrate":
                for addr, identifier in import_list(desired, current, managed):
                    terraform(auth, "import", "-no-color", addr, identifier)
            else:
                require(managed, "Перед деплоем перенесите локальный state в закрытый backend")
        saved = str(Path(tmp) / "private.tfplan")
        terraform(auth, "plan", "-parallelism=1", "-lock-timeout=60s", "-no-color", "-out=" + saved,
                  *(["-refresh=false"] if offline else []))
        plan = json.loads(terraform(auth, "show", "-json", saved, quiet=True))
        check_changes(plan, action == "migrate")
        require(planned_records(plan) == desired, "План расходится с records.json")
        print(f"Проверено {len(desired)} DNS-записей.")
        if offline or action == "plan":
            return
        terraform(auth, "apply", "-no-color", "-lock-timeout=60s", "-parallelism=1", saved)
        after = live_records(request(auth, "zone/get_resource_records"))
        require(desired <= after, "REG.RU не вернул все ожидаемые записи")
        if action == "migrate" or os.getenv("DNS_UPDATE_SOA") == "true":
            request(auth, "zone/update_soa", ttl=CONFIG["ttl"], minimum_ttl=CONFIG["minimum_ttl"])
            print("REG.RU принял TTL. Проверьте публикацию на обоих NS.")
        terraform(auth, "plan", "-no-color", "-parallelism=1", "-detailed-exitcode")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "probe", "plan", "migrate", "deploy"])
    try:
        run(parser.parse_args().action)
    except (OSError, RuntimeError, KeyError, ValueError, subprocess.TimeoutExpired) as error:
        sys.exit(str(error))
