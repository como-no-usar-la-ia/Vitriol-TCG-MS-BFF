"""Utilidad para obtener la IP real del cliente solo desde proxies confiables."""

import ipaddress


def get_trusted_client_ip(
    direct_ip: str,
    forwarded_for: str | None,
    real_ip: str | None,
    trusted_cidrs: list[str],
) -> str:
    """Retorna la IP real del cliente. Solo confía en X-Forwarded-For si direct_ip es un proxy trusted.

    Args:
        direct_ip: IP de la conexión directa (request.client.host)
        forwarded_for: Valor del header X-Forwarded-For (puede ser None)
        real_ip: Valor del header X-Real-IP (puede ser None)
        trusted_cidrs: Lista de CIDRs confiables (proxies internos)

    Returns:
        IP real del cliente
    """
    try:
        addr = ipaddress.ip_address(direct_ip)
        for cidr in trusted_cidrs:
            if addr in ipaddress.ip_network(cidr, strict=False):
                if forwarded_for:
                    return forwarded_for.split(",")[0].strip()
                if real_ip:
                    return real_ip
    except ValueError:
        pass
    return direct_ip


__all__ = ["get_trusted_client_ip"]
