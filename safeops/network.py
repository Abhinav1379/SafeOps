"""Read-only adapter inspection and explicitly initiated bounded TCP/DNS probes."""
import ipaddress
import os
import queue
import re
import socket
import statistics
import threading
import time

import psutil

from safeops.common import utc_now
from safeops.diagnostics import wmi_query


def adapter_information(provider=psutil):
    stats, addresses = provider.net_if_stats(), provider.net_if_addrs()
    counters = provider.net_io_counters(pernic=True)
    configurations, errors = [], []
    if os.name == "nt":
        try:
            configurations = wmi_query(
                "SELECT Description,IPAddress,DefaultIPGateway,DNSServerSearchOrder FROM Win32_NetworkAdapterConfiguration WHERE IPEnabled=True",
                ("Description", "IPAddress", "DefaultIPGateway", "DNSServerSearchOrder"))
        except Exception as exc:
            errors.append(f"Gateway/DNS provider is Unavailable: {exc}")
    adapters = []
    for name, entries in addresses.items():
        interface = stats.get(name)
        io = counters.get(name)
        ips = [entry.address for entry in entries if entry.family in {socket.AF_INET, socket.AF_INET6}]
        match = next((configuration for configuration in configurations
                      if set(configuration.get("IPAddress") or []) & set(ips)), {})
        adapters.append({"name": name, "state": "Up" if interface and interface.isup else "Down" if interface else "Unavailable",
                         "speed_mbps": interface.speed if interface and interface.speed > 0 else None,
                         "mtu": interface.mtu if interface else None, "ip_addresses": ips,
                         "gateway": match.get("DefaultIPGateway"), "dns_servers": match.get("DNSServerSearchOrder"),
                         "bytes_received": io.bytes_recv if io else None, "bytes_sent": io.bytes_sent if io else None,
                         "packets_received": io.packets_recv if io else None, "packets_sent": io.packets_sent if io else None,
                         "errors_in": io.errin if io else None, "errors_out": io.errout if io else None})
    try:
        connections = provider.net_connections(kind="inet")
        counts = {}
        for connection in connections:
            state = str(connection.status)
            counts[state] = counts.get(state, 0) + 1
    except (psutil.Error, OSError) as exc:
        counts = None
        errors.append(f"Connection statistics are Unavailable: {exc}")
    return {"timestamp": utc_now(), "adapters": adapters, "connection_states": counts, "errors": errors}


def validate_host(host):
    host = host.strip()
    if not host or len(host) > 253 or any(char.isspace() for char in host):
        raise ValueError("Enter a hostname or IP address, without a URL or spaces.")
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    if not re.fullmatch(r"(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.?", host):
        raise ValueError("Enter a valid hostname or IP address.")
    if any(not label or len(label) > 63 or label.startswith("-") or label.endswith("-") for label in host.rstrip(".").split(".")):
        raise ValueError("The hostname contains an invalid label.")
    return host


def resolve(host, *, timeout=5, resolver=socket.getaddrinfo, port=443):
    host = validate_host(host)
    results = queue.Queue(maxsize=1)

    def lookup():
        try:
            results.put((True, resolver(host, port, type=socket.SOCK_STREAM)))
        except OSError as exc:
            results.put((False, str(exc)))

    threading.Thread(target=lookup, daemon=True, name="safeops-dns").start()
    try:
        success, value = results.get(timeout=timeout)
    except queue.Empty as exc:
        raise TimeoutError("DNS lookup timed out. No system changes were made.") from exc
    if not success:
        raise OSError(value)
    return value


def connectivity(host, port=443, *, timeout=3, resolver=socket.getaddrinfo, connector=socket.create_connection):
    host = validate_host(host)
    port = int(port)
    if not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535.")
    started = time.perf_counter()
    resolved = resolve(host, timeout=timeout, resolver=resolver, port=port)
    addresses = list(dict.fromkeys(item[4][0] for item in resolved))
    dns_ms = (time.perf_counter() - started) * 1000
    attempts, errors = [], []
    for address in addresses[:2]:
        try:
            started = time.perf_counter()
            with connector((address, port), timeout=timeout):
                attempts.append((time.perf_counter() - started) * 1000)
        except OSError as exc:
            errors.append(f"{address}: {exc}")
    return {"timestamp": utc_now(), "host": host, "port": port, "resolved_addresses": addresses,
            "dns_ms": round(dns_ms, 2), "connected": bool(attempts),
            "tcp_latency_ms": round(statistics.median(attempts), 2) if attempts else None,
            "errors": errors, "method": "TCP connection handshake; this is not ICMP ping. No payload is sent."}
