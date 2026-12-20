#!/usr/bin/env python3
"""Compare the BIND baseline or authoritative servers with the managed RRsets."""
import argparse
import socket
import sys

import dns.flags
import dns.message
import dns.query
import dns.rcode
import dns.rdatatype
import dns.zone

from zone import CONFIG, ROOT, ZONE, flatten, require

SERVERS = {
    "timeweb": ("ns1.timeweb.ru", "ns2.timeweb.ru", "ns3.timeweb.org", "ns4.timeweb.org"),
    "regru": ("ns1.reg.ru", "ns2.reg.ru"),
}


def values(name, kind, rrset):
    require(rrset.ttl == CONFIG["ttl"], f"{name} {kind}: TTL {rrset.ttl}")
    for rr in rrset:
        if kind == "MX":
            yield name, kind, rr.preference, rr.exchange.to_text().rstrip(".")
        elif kind == "TXT":
            yield name, kind, 0, b"".join(rr.strings).decode()
        else:
            yield name, kind, 0, rr.address


def baseline():
    path = ROOT / "snapshots/dns/samaracb.ru-2026-12-20.zone"
    snapshot = dns.zone.from_file(str(path), origin=ZONE + ".", check_origin=False)
    return {record for n, data in snapshot.iterate_rdatasets()
            for record in values(n.to_text(), dns.rdatatype.to_text(data.rdtype), data)}


def lookup(server, expected):
    address = socket.gethostbyname(server)

    def query(name, kind):
        owner = ZONE + "." if name == "@" else f"{name}.{ZONE}."
        q = dns.message.make_query(owner, kind)
        q.flags &= ~dns.flags.RD
        r, _ = dns.query.udp_with_fallback(q, address, timeout=6)
        require(r.rcode() == dns.rcode.NOERROR and r.flags & dns.flags.AA,
                f"{server} {owner} {kind}: {dns.rcode.to_text(r.rcode())}, требуется AA")
        return r.find_rrset(r.answer, q.question[0].name, dns.rdataclass.IN, dns.rdatatype.from_text(kind))

    soa = query("@", "SOA")[0]
    require(soa.minimum == CONFIG["minimum_ttl"], f"{server}: SOA minimum {soa.minimum}")
    return {record for name, kind in sorted({row[:2] for row in expected})
            for record in values(name, kind, query(name, kind))}


def check(source):
    expected = flatten(CONFIG["sets"])
    for server in SERVERS.get(source, ("snapshot",)):
        actual = baseline() if server == "snapshot" else lookup(server, expected)
        require(actual == expected, f"{server}: расхождения {sorted(actual ^ expected)}")
        print(f"{server}: совпало {len(actual)} записей, TTL {CONFIG['ttl']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=["snapshot", *SERVERS])
    try:
        check(parser.parse_args().source)
    except (RuntimeError, OSError, KeyError, dns.exception.DNSException) as exc:
        sys.exit(str(exc))
