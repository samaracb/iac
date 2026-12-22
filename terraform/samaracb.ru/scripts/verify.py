"""Compare the Terraform input with a BIND snapshot or the authoritative DNS servers."""
import argparse
import json
import socket
from pathlib import Path

import dns.flags
import dns.message
import dns.query
import dns.rcode
import dns.rdataset
import dns.zone

WORK = Path(__file__).resolve().parents[1]
ZONE = WORK.name + "."
CONFIG = json.loads((WORK / "records.json").read_text())
SERVERS = {
    "timeweb": ("ns1.timeweb.ru", "ns2.timeweb.ru", "ns3.timeweb.org", "ns4.timeweb.org"),
    "regru": ("ns1.reg.ru", "ns2.reg.ru"),
}


def expected_sets():
    for kind, names in CONFIG["sets"].items():
        for name, items in names.items():
            owner = ZONE if name == "@" else f"{name}.{ZONE}"
            if kind == "MX":
                items = [f"{mx['priority']} {host.rstrip('.')}." for mx in items for host in mx["servers"]]
            elif kind == "TXT":
                items = [json.dumps(text, ensure_ascii=False) for text in items]
            yield (owner, kind), dns.rdataset.from_text("IN", kind, CONFIG["ttl"], *items)


def query(ip, owner, kind, *, absent=False):
    q = dns.message.make_query(owner, kind)
    q.flags &= ~dns.flags.RD
    r, _ = dns.query.udp_with_fallback(q, ip, timeout=6)
    if absent:
        if not (r.flags & dns.flags.AA and r.rcode() in (dns.rcode.NXDOMAIN, dns.rcode.NOERROR)
                and not r.answer and any(rr.rdtype == dns.rdatatype.SOA for rr in r.authority)):
            raise SystemExit(f"{ip} {owner} {kind}: ожидался авторитетный ответ об отсутствии записи")
        return
    if not r.flags & dns.flags.AA or r.rcode() != dns.rcode.NOERROR:
        raise SystemExit(f"{ip} {owner} {kind}: нет авторитетного ответа, {dns.rcode.to_text(r.rcode())}")
    return r.find_rrset(r.answer, q.question[0].name, dns.rdataclass.IN, dns.rdatatype.from_text(kind))


def contents(rrset):
    # A single TXT record can consist of several DNS character strings.
    if rrset.rdtype == dns.rdatatype.TXT:
        return {b"".join(rr.strings) for rr in rrset}
    return set(rrset)


def verify(source):
    expected = dict(expected_sets())
    wildcard = ("*." + ZONE, "A")
    if source == "snapshot" or source in SERVERS["timeweb"]:
        path = WORK.parents[1] / "snapshots/dns/samaracb.ru-2026-12-20.zone"
        zone = dns.zone.from_file(str(path), origin=ZONE, relativize=False, check_origin=False)
        actual = {(str(n), data.rdtype.name): data for n, data in zone.iterate_rdatasets()}
        # Only the retired apex wildcard may be absent from the original sets.
        if wildcard not in expected:
            actual.pop(wildcard, None)
        if missing := actual.keys() - expected.keys():
            raise SystemExit(f"Отсутствуют наборы из снимка: {missing}")
        # Additions since the migration belong only to the live zone.
        expected = {key: expected[key] for key in actual}
    if source != "snapshot":
        ip = socket.gethostbyname(source)
        soa = query(ip, ZONE, "SOA")
        if min(soa.ttl, soa[0].minimum) != CONFIG["minimum_ttl"]:
            raise SystemExit(f"{source}: отличается TTL отрицательных ответов")
        actual = {key: query(ip, *key) for key in expected}
        if source in SERVERS["regru"] and wildcard not in expected:
            query(ip, *wildcard, absent=True)
    for key, wanted in expected.items():
        found = actual[key]
        if found.ttl != wanted.ttl or contents(found) != contents(wanted):
            raise SystemExit(f"{source} {key}: ожидалось {wanted}, получено {found}")
    print(f"{source}: совпало {sum(map(len, expected.values()))} записей, TTL {CONFIG['ttl']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=["snapshot", *SERVERS])
    for server in SERVERS.get(parser.parse_args().source, ("snapshot",)):
        verify(server)
