"""Identificación conservadora del cliente para el límite de intentos de acceso."""

from ipaddress import ip_address


def client_ip_from_trusted_proxy(request):
    """Acepta X-Forwarded-For solo desde Caddy local y con una única IP válida.

    Gunicorn debe escuchar exclusivamente en loopback. Ante una cadena o un
    encabezado inválido se usa el par inmediato, sin confiar en valores enviados
    por un cliente que se conecte directamente.
    """
    try:
        peer = ip_address(request.META.get("REMOTE_ADDR", ""))
    except ValueError:
        return None

    if str(peer) in {"127.0.0.1", "::1"}:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").strip()
        if forwarded and "," not in forwarded:
            try:
                return str(ip_address(forwarded))
            except ValueError:
                pass
    return str(peer)
