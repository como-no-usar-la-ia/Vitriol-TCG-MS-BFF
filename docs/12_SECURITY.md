# Seguridad en BFF Service

Este documento describe todas las medidas de seguridad implementadas en el BFF API Gateway para proteger contra ataques comunes.

## Tabla de Contenidos

1. [Protección DDoS](#protección-ddos)
2. [SQL Injection](#sql-injection)
3. [Rate Limiting de Autenticación](#rate-limiting-de-autenticación)
4. [Validación de Contraseñas](#validación-de-contraseñas)
5. [Headers de Seguridad](#headers-de-seguridad)
6. [Validación de JWT Secret](#validación-de-jwt-secret)

---

## Protección DDoS

### Arquitectura de 5 Capas

```
┌─────────────────────────────────────────────────────────────┐
│  Capa 1: Nginx Reverse Proxy                                │
│  - Rate limiting por zona                                   │
│  - Limitación de conexiones simultáneas                     │
│  - Timeout de lectura/escritura                             │
└─────────────────────────────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────┐
│  Capa 2: Redis Sliding Window                              │
│  - Rate limiting global distribuido                         │
│  - Tres niveles: IP, usuario, tenant                       │
└─────────────────────────────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────┐
│  Capa 3: FastAPI Middleware (PayloadSizeMiddleware)        │
│  - Límite de tamaño de body (10MB default)                  │
│  - Límites por endpoint                                     │
└─────────────────────────────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────┐
│  Capa 4: Rate Limit Middleware                             │
│  - Límites por tenant (1000/hora)                          │
│  - Límites por usuario (100/minuto)                        │
│  - Límites por IP (10/segundo burst)                       │
└─────────────────────────────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────────┐
│  Capa 5: IP Blocking Service                               │
│  - Auto-bloqueo tras 5 violaciones                         │
│  - Duración de bloqueo: 1 hora                             │
│  - Endpoint administrativo para gestión manual              │
└─────────────────────────────────────────────────────────────┘
```

### Configuración

```python
# Configuración en settings.py
max_body_size: int = 10 * 1024 * 1024  # 10MB
rate_limit_enabled: bool = True  # Auto en producción
rate_limit_per_tenant: int = 1000  # Por hora
rate_limit_per_user: int = 100     # Por minuto
rate_limit_per_ip: int = 10        # Por segundo (burst)
```

---

## SQL Injection

### Protección

1. **SQLAlchemy ORM**: Queries parametrizadas por defecto
2. **Detección Adicional**: `mtcg_common/security/sql_injection.py`

### Patrones Detectados

- UNION-based injection
- Boolean-based blind injection
- Time-based blind injection
- Stacked queries
- Comment sequences
- Error-based injection

### Uso

```python
from mtcg_common.security.sql_injection import validate_query_params

# Valida parámetros de entrada
validated = validate_query_params({"email": user_input, "name": name})
```

---

## Rate Limiting de Autenticación

### AuthRateLimiter

El servicio `AuthRateLimiter` provee protección específica para endpoints sensibles de autenticación:

```python
from bff_service.security.auth_rate_limit import AuthRateLimiter

limiter = AuthRateLimiter(
    max_attempts_per_ip=10,      # 10 intentos fallidos por IP
    max_attempts_per_email=5,    # 5 intentos fallidos por email
    window_seconds=900,          # Ventana de 15 minutos
    lockout_seconds=3600,        # Bloqueo de 1 hora
)
```

### Características

| Característica | Descripción |
|---------------|-------------|
| **Tracking por IP** | Previene ataques distribuidos |
| **Tracking por Email** | Previene ataques dirigidos |
| **Graduated Backoff** | Mayores delays con más fallos |
| **Lockout Temporal** | Bloqueo automático tras threshold |
| **Reset en Login Exitoso** | Limpia contador de fallos del email |
| **Limpieza Automática** | Remove datos viejos periódicamente |

### Endpoints Protegidos

- `POST /api/v1/auth/register`
- `POST /api/v1/auth/login`

### Mensajes de Error

```
# Rate limit excedido (IP)
HTTP 429 Too Many Requests
{
  "error": "Too many attempts. Please try again later.",
  "code": "rate_limit_exceeded"
}

# Rate limit excedido (Email)
HTTP 429 Too Many Requests
{
  "error": "Account temporarily locked due to too many failed attempts.",
  "code": "rate_limit_exceeded"
}
```

### API Administrativa

```python
from bff_service.security.auth_rate_limit import get_auth_rate_limiter

limiter = get_auth_rate_limiter()

# Consultar intentos restantes
ip_remaining, email_remaining = limiter.get_remaining_attempts(request, email)

# Limpiar IP manualmente
limiter.clear_ip("192.0.2.18")

# Limpiar email manualmente
limiter.clear_email("user@example.com")
```

---

## Validación de Contraseñas

### Password Strength Validator

El módulo `mtcg_common/security/password_strength.py` valida la fortaleza de contraseñas.

### Chequeos Realizados

| Chequeo | Descripción |
|---------|-------------|
| **Longitud mínima** | 8 caracteres |
| **Variedad de caracteres** | Mayúsculas, minúsculas, dígitos |
| **Entropía mínima** | 40 bits |
| **Contraseñas comunes** | Rechaza 100+ contraseñas comunes |
| **Patrones de teclado** | Detecta __REDACTADO_PASSWORDS__, asdfgh, etc. |
| **Patrones secuenciales** | Detecta abc, 123, etc. |
| **Caracteres repetidos** | Detecta aaa, 111, etc. |
| **Partes de email** | Rechaza si contiene parte del email |

### Uso

```python
from mtcg_common.security.password_strength import validate_password, get_error_message

# Validar contraseña
is_valid, errors = validate_password(
    password="__REDACTADO_PASSWORD__",
    email="user@example.com"  # Opcional: para chequear inclusión
)

if not is_valid:
    for error_code in errors:
        print(get_error_message(error_code))
```

### Errores Devueltos

| Código | Mensaje |
|--------|---------|
| `too_short` | Password must be at least 8 characters long |
| `too_weak` | Password is too __REDACTADO_PASSWORD__. Please use a more complex password |
| `common_password` | __REDACTADO_COMMON_PASSWORD__ |
| `keyboard_pattern` | Password contains keyboard patterns (e.g., __REDACTADO_PASSWORDS__) |
| `sequential_pattern` | Password contains sequential patterns (e.g., abc, 123) |
| `repeated_characters` | Password contains repeated characters (e.g., aaa) |
| `numbers_only` | Password cannot contain only numbers |
| `letters_only` | Password cannot contain only letters |
| `missing_uppercase` | Password must contain at least one uppercase letter |
| `missing_lowercase` | Password must contain at least one __REDACTADO_PASSWORDS__ letter |
| `missing_digit` | Password must contain at least one digit |
| `contains_email` | Password cannot contain part of your email address |

### Ejemplos de Contraseñas

❌ **Rechazadas**:
- `password` (común)
- `__REDACTADO_PASSWORD__` (patrón secuencial "123")
- `qwerty123` (patrón de teclado)
- `aaaaaa1` (caracteres repetidos)

✅ **Aceptadas**:
- `__REDACTADO_PASSWORD__`
- `Tr0ub4dor&3`
- `__REDACTADO_PASSWORD__` (sin dígitos, fallará `missing_digit`)
- `MyV3ry$tr0ng!P@ssw0rd`

---

## Headers de Seguridad

### SecurityHeadersMiddleware

Middleware que agrega headers de seguridad a todas las respuestas HTTP.

### Headers Implementados

| Header | Valor | Propósito |
|--------|-------|-----------|
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains; preload` | Forzar HTTPS (solo prod) |
| `Content-Security-Policy` | `default-src 'self'; ...` | Controlar carga de recursos |
| `X-Content-Type-Options` | `nosniff` | Prevenir MIME sniffing |
| `X-Frame-Options` | `SAMEORIGIN` | Prevenir clickjacking |
| `X-XSS-Protection` | `1; mode=block` | Activar filtro XSS del browser |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | Controlar info de referrer |
| `Permissions-Policy` | `geolocation=(), camera=(), ...` | Restringir features del browser |
| `Cross-Origin-Opener-Policy` | `same-origin` | Controlar acceso cross-origin |
| `Cross-Origin-Resource-Policy` | `same-site` | Controlar acceso a recursos |
| `Cache-Control` | `no-store, no-cache` (non-GET) | Prevenir cache de respuestas sensibles |

### Configuración por Ambiente

```python
# Producción
SecurityHeadersConfig(
    hsts_enabled=True,
    hsts_max_age=31536000,  # 1 año
    hsts_include_subdomains=True,
    hsts_preload=True,
)

# Staging
SecurityHeadersConfig(
    hsts_enabled=True,
    hsts_max_age=86400,  # 1 día
    hsts_include_subdomains=False,
    hsts_preload=False,
)

# Desarrollo
SecurityHeadersConfig(
    hsts_enabled=False,  # HTTP en dev
)
```

### CSP Directivas (API)

```http
Content-Security-Policy: default-src 'self'; \
script-src 'self' 'unsafe-inline' 'unsafe-eval'; \
style-src 'self' 'unsafe-inline'; \
img-src 'self' data: https:; \
font-src 'self' data:; \
connect-src 'self'; \
frame-ancestors 'none'; \
base-uri 'self'; \
form-action 'self'; \
frame-src 'none'; \
object-src 'none'
```

---

## Validación de JWT Secret

### ConfigValidator

El validador de configuración rechaza valores inseguros en producción.

### Chequeos en Producción

| Variable | Requisito |
|----------|-----------|
| `BFF_JWT_SECRET_KEY` | - No usar valores default<br>- Mínimo 32 caracteres<br>- Entropía mínima de 20 bytes |

### Valores Rechazados

```python
# Default values (case-insensitive)
"change-this-secret-key-in-production"
"change-me"
"secret"
"password"
"admin"
"default_secret_key"
# ... más de 10 valores comunes
```

### Error en Producción

```
ValueError: JWT_SECRET_KEY cannot use default value in production.
Set BFF_JWT_SECRET_KEY environment variable to a secure random value
(at least 32 characters). Generate one with:
python -c 'import secrets; print(secrets.token_urlsafe(32))'
```

### Generación de Secret Seguro

```bash
# Opción 1: Python
python -c 'import secrets; print(secrets.token_urlsafe(32))'

# Opción 2: OpenSSL
openssl rand -base64 32

# Opción 3: Desde el paquete mtcg_common
python -c 'from mtcg_common.security.config_validator import generate_secret_key; print(generate_secret_key())'
```

---

## Checklist de Seguridad para Deploy

### Pre-Producción

- [ ] Generar `BFF_JWT_SECRET_KEY` único
- [ ] Verificar que `ENVIRONMENT=production`
- [ ] Configurar `rate_limit_enabled=true`
- [ ] Verificar conexión Redis para rate limiting
- [ ] Configurar `CORS_ALLOWED_ORIGINS` específico
- [ ] Habilitar HTTPS y HSTS

### Post-Deploy

- [ ] Verificar headers de seguridad en respuestas
- [ ] Probar rate limiting con intentos fallidos
- [ ] Verificar validación de contraseñas comunes
- [ ] Monitorear alerts de DDoS en Prometheus
- [ ] Revisar logs de autenticación

### Monitoreo

| Métrica | Alerta |
|---------|--------|
| `rate_limit_blocked_total` | > 100/min |
| `auth_failed_attempts_total` | > 10/min por IP |
| `ip_blocks_total` | Cualquier incremento |
| `ddos_attack_detected` | Cualquier valor |

---

## Referencias

- [OWASP Top 10](https://owasp.org/www-project-top-ten/)
- [OWASP Cheat Sheet Series](https://cheatsheetseries.owasp.org/)
- [MDN HTTP Headers](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers)
