"""DNS MX record validator using dnspython."""

from __future__ import annotations

from dataclasses import dataclass

import dns.exception
import dns.resolver


@dataclass(frozen=True)
class MxOutcome:
    """Result of checking DNS MX records for an email domain."""

    valid: bool
    records: list[str]
    reason: str = ""


def _resolve_mx(
    domain: str,
    timeout: float,
    nameservers: list[str] | None = None,
) -> MxOutcome:
    resolver = dns.resolver.Resolver()
    if nameservers:
        resolver.nameservers = nameservers
    resolver.timeout = min(1.5, timeout)
    resolver.lifetime = timeout

    try:
        answers = resolver.resolve(domain, "MX")
        hosts = sorted(
            str(rdata.exchange).rstrip(".").lower()
            for rdata in answers
            if str(rdata.exchange).strip() not in {"", "."}
        )
        if hosts:
            return MxOutcome(valid=True, records=hosts, reason="ok")
        return MxOutcome(valid=False, records=[], reason="null_mx_rfc7505")
    except dns.resolver.NXDOMAIN:
        return MxOutcome(valid=False, records=[], reason="nxdomain")
    except dns.resolver.NoAnswer:
        return MxOutcome(valid=False, records=[], reason="sin_registros_mx")
    except dns.resolver.NoNameservers:
        return MxOutcome(valid=False, records=[], reason="sin_nameservers")
    except dns.exception.Timeout:
        return MxOutcome(valid=False, records=[], reason="dns_timeout")
    except dns.exception.DNSException as exc:
        return MxOutcome(valid=False, records=[], reason=f"dns_error:{type(exc).__name__}")


def validate_email_mx(
    email: str,
    timeout: float = 5.0,
    cache: dict[str, MxOutcome] | None = None,
) -> MxOutcome:
    """Verify whether the domain part of an email address has valid MX records."""
    if not email or "@" not in email:
        return MxOutcome(valid=False, records=[], reason="email_invalido")

    raw_domain = email.rsplit("@", 1)[1].strip().lower().rstrip(".")
    if not raw_domain or "." not in raw_domain:
        return MxOutcome(valid=False, records=[], reason="dominio_invalido")

    try:
        domain = raw_domain.encode("idna").decode("ascii")
    except UnicodeError:
        return MxOutcome(valid=False, records=[], reason="idna_invalido")

    if cache is not None and domain in cache:
        return cache[domain]

    outcome = _resolve_mx(domain, timeout=timeout)
    if outcome.reason in {"dns_timeout", "sin_nameservers"}:
        fallback = _resolve_mx(domain, timeout=timeout, nameservers=["1.1.1.1", "8.8.8.8"])
        if fallback.valid or fallback.reason not in {"dns_timeout", "sin_nameservers"}:
            outcome = fallback

    if cache is not None:
        cache[domain] = outcome
    return outcome
