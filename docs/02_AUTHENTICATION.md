# Authentication - BFF API Gateway

## Overview

El BFF API Gateway implementa autenticación basada en JWT con email/password para el Multi-TCG Card Collection Management System. Esta documentación describe la implementación completa del sistema de autenticación.

## Arquitectura

### Almacenamiento

- **Base de datos**: PostgreSQL con tablas dedicadas `auth_user`, `auth_refresh_token` y `auth_audit_log`
- **Tokens**:
  - Access tokens: JWT sin estado (60 minutos de validez)
  - Refresh tokens: __REDACTADO_TOKENS__ en base de datos con soporte de revocación (30 días de validez)

### Características de Seguridad

| Característica | Implementación |
|----------------|----------------|
| Hash de contraseñas | bcrypt 5.0.0 con 12 rounds |
| Rotación de tokens | Sí, en cada refresh |
| Logging de auditoría | Todos los eventos de autenticación |
| Expiración configurable | Por variables de entorno |
| Validación de entrada | En todos los endpoints |
| **Rate limiting auth** | AuthRateLimiter (10/IP, 5/email por 15min) |
| **Validación de passwords** | Chequeo de contraseñas comunes y patrones |
| **Headers de seguridad** | HSTS, CSP, X-Frame-Options, etc. |
| **Validación JWT Secret** | Rechaza defaults en producción |

### Dependencias

```toml
# Seguridad
pyjwt>=2.8.0          # JWT creation/validation
bcrypt>=4.0.0         # Password hashing (usando bcrypt 5.0.0)
python-multipart>=0.0.9  # Form data support

# Base de datos
sqlalchemy[asyncio]>=2.0.0  # Async ORM
asyncpg>=0.29.0            # Async PostgreSQL driver
```

## Esquema de Base de Datos

### Tabla `auth_user`

```sql
CREATE TABLE auth_user (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id UUID NOT NULL DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL DEFAULT gen_random_uuid(),
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(255),
    role VARCHAR(50) NOT NULL DEFAULT 'user',
    is_active BOOLEAN NOT NULL DEFAULT true,
    is_verified BOOLEAN NOT NULL DEFAULT false,
    verified_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    last_login_at TIMESTAMP WITH TIME ZONE
);
```

### Tabla `auth_refresh_token`

```sql
CREATE TABLE auth_refresh_token (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth_user(id) ON DELETE CASCADE,
    tenant_id UUID NOT NULL,
    token_hash VARCHAR(255) NOT NULL UNIQUE,
    device_info VARCHAR(500),
    is_revoked BOOLEAN NOT NULL DEFAULT false,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    revoked_at TIMESTAMP WITH TIME ZONE,
    rotated_to_id UUID REFERENCES auth_refresh_token(id) ON DELETE SET NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
    last_used_at TIMESTAMP WITH TIME ZONE,
    last_used_ip VARCHAR(45),
    last_used_user_agent VARCHAR(500)
);
```

### Tabla `auth_audit_log`

```sql
CREATE TABLE auth_audit_log (
    id SERIAL PRIMARY KEY,
    user_id UUID REFERENCES auth_user(id) ON DELETE SET NULL,
    tenant_id UUID NOT NULL,
    event_type VARCHAR(50) NOT NULL,
    event_status VARCHAR(20) NOT NULL,
    ip_address VARCHAR(45),
    user_agent VARCHAR(500),
    request_id VARCHAR(100),
    metadata JSONB DEFAULT '{}',
    occurred_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);
```

## API Endpoints

### Endpoints Públicos (Sin Autenticación)

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/api/v1/auth/register` | Registrar nuevo usuario |
| POST | `/api/v1/auth/login` | Iniciar sesión con email/password |
| POST | `/api/v1/auth/refresh` | Refrescar access token |

### Endpoints Protegidos (Requieren Autenticación)

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| POST | `/api/v1/auth/logout` | Revocar refresh token |
| POST | `/api/v1/auth/change-password` | Cambiar contraseña |
| GET | `/api/v1/auth/me` | Obtener información del usuario actual |

## Esquemas de Request/Response

### Registro (Register)

**Request:**
```json
{
  "email": "usuario@ejemplo.com",
  "password": "__REDACTADO_PASSWORD__",
  "full_name": "Juan Pérez"
}
```

**Requisitos de contraseña:**
- Mínimo 8 caracteres
- Al menos una letra mayúscula
- Al menos una letra minúscula
- Al menos un dígito
- **NO** puede ser una contraseña común (rechaza 100+ passwords comunes)
- **NO** puede contener patrones de teclado (__REDACTADO_PASSWORDS__, asdfgh, etc.)
- **NO** puede contener patrones secuenciales (abc, 123, etc.)
- **NO** puede contener caracteres repetidos (aaa, 111, etc.)
- **NO** puede contener parte del email del usuario
- Entropía mínima de 40 bits

**Response (201):**
```json
{
  "id": "123e4567-e89b-12d3-a456-426614174000",
  "user_id": "987fcdeb-51a2-43f1-a456-426614174000",
  "tenant_id": "abc12345-67c8-90ab-def0-1234567890ab",
  "email": "usuario@ejemplo.com",
  "full_name": "Juan Pérez",
  "role": "user",
  "is_active": true,
  "is_verified": false,
  "created_at": "2024-01-15T10:30:00Z",
  "last_login_at": null
}
```

**Error (400):**
```json
{
  "detail": {
    "error": "User with email usuario@ejemplo.com already exists",
    "code": "user_already_exists"
  }
}
```

### Login

**Request:**
```json
{
  "email": "usuario@ejemplo.com",
  "password": "__REDACTADO_PASSWORD__"
}
```

**Response (200):**
```json
{
  "access_token": "__REDACTADO_ACCESS_TOKEN__...",
  "refresh_token": "__REDACTADO_ACCESS_TOKEN__...",
  "token_type": "bearer",
  "expires_in": 3600
}
```

**Error (401):**
```json
{
  "detail": {
    "error": "Invalid email or password",
    "code": "invalid_credentials"
  }
}
```

### Refresh Token

**Request:**
```json
{
  "refresh_token": "__REDACTADO_ACCESS_TOKEN__..."
}
```

**Response (200):**
```json
{
  "access_token": "__REDACTADO_ACCESS_TOKEN__...",
  "refresh_token": "__REDACTADO_ACCESS_TOKEN__...",
  "token_type": "bearer",
  "expires_in": 3600
}
```

**Nota:** El refresh token se rota en cada uso. El anterior se revoca automáticamente.

### Logout

**Request:**
```json
{
  "refresh_token": "__REDACTADO_ACCESS_TOKEN__..."
}
```

**Response (204):** No content

### Cambio de Contraseña

**Request:**
```json
{
  "current_password": "__REDACTADO_CURRENT_PASSWORD__",
  "new_password": "__REDACTADO_NEW_PASSWORD__"
}
```

**Response (204):** No content

**Nota:** Todos los refresh tokens existentes se revocan automáticamente al cambiar la contraseña.

### Obtener Usuario Actual

**Response (200):**
```json
{
  "id": "123e4567-e89b-12d3-a456-426614174000",
  "user_id": "987fcdeb-51a2-43f1-a456-426614174000",
  "tenant_id": "abc12345-67c8-90ab-def0-1234567890ab",
  "email": "usuario@ejemplo.com",
  "full_name": "Juan Pérez",
  "role": "user",
  "is_active": true,
  "is_verified": false,
  "created_at": "2024-01-15T10:30:00Z",
  "last_login_at": "2024-01-20T15:45:00Z"
}
```

## Ejemplos de Uso

### Registrar un Nuevo Usuario

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "usuario@ejemplo.com",
    "password": "__REDACTADO_PASSWORD__",
    "full_name": "Juan Pérez"
  }'
```

### Iniciar Sesión

```bash
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{
    "email": "usuario@ejemplo.com",
    "password": "__REDACTADO_PASSWORD__"
  }'
```

### Acceder a Endpoint Protegido

```bash
curl -X GET http://localhost:8000/api/v1/auth/me \
  -H "Authorization: Bearer <access_token>"
```

### Refrescar Token

```bash
curl -X POST http://localhost:8000/api/v1/auth/refresh \
  -H "Content-Type: application/json" \
  -d '{
    "refresh_token": "<refresh_token>"
  }'
```

### Cerrar Sesión

```bash
curl -X POST http://localhost:8000/api/v1/auth/logout \
  -H "Content-Type: application/json" \
  -d '{
    "refresh_token": "<refresh_token>"
  }'
```

### Cambiar Contraseña

```bash
curl -X POST http://localhost:8000/api/v1/auth/change-password \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{
    "current_password": "__REDACTADO_CURRENT_PASSWORD__",
    "new_password": "__REDACTADO_NEW_PASSWORD__"
  }'
```

## Configuración

### Variables de Entorno

| Variable | Descripción | Default |
|----------|-------------|---------|
| `BFF_JWT_SECRET_KEY` | Clave de firma JWT | **Obligatorio en producción** |
| `BFF_JWT_ALGORITHM` | Algoritmo JWT | `HS256` |
| `BFF_JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Validez access token | `60` |
| `BFF_JWT_REFRESH_TOKEN_EXPIRE_DAYS` | Validez refresh token | `30` |
| `BFF_DATABASE_URL` | Conexión a base de datos | `postgresql://...` |

### Ejemplo .env

```bash
# Configuración JWT
BFF_JWT_SECRET_KEY=__REDACTADO_BFF_JWT_SECRET_KEY__
BFF_JWT_ALGORITHM=HS256
BFF_JWT_ACCESS_TOKEN_EXPIRE_MINUTES=60
BFF_JWT_REFRESH_TOKEN_EXPIRE_DAYS=30

# Base de datos
BFF_DATABASE_URL=postgresql+asyncpg://__REDACTADO_URL_CON_CREDENCIAL_DE_MICROSERVICES_SEAR__@localhost:5432/mtcg
```

## Formato de Tokens

### Access Token Payload

```json
{
  "sub": "987fcdeb-51a2-43f1-a456-426614174000",
  "tenant_id": "abc12345-67c8-90ab-def0-1234567890ab",
  "email": "usuario@ejemplo.com",
  "role": "user",
  "exp": 1705749600,
  "iat": 1705746000,
  "jti": "a1b2c3d4e5f6",
  "type": "access"
}
```

### Refresh Token Payload

```json
{
  "sub": "987fcdeb-51a2-43f1-a456-426614174000",
  "tenant_id": "abc12345-67c8-90ab-def0-1234567890ab",
  "email": "usuario@ejemplo.com",
  "role": "user",
  "exp": 1708340800,
  "iat": 1705746000,
  "jti": "x1y2z3w4v5u6",
  "type": "refresh"
}
```

## Middleware de Autenticación

El BFF utiliza middleware de autenticación JWT compatible con HTTP y WebSocket:

### JWTAuthMiddlewareASGI (WebSocket-Compatible)

**Archivo:** `src/bff_service/api/middleware/websocket_compat.py`

El middleware implementa ASGI puro para soportar ambos tipos de conexión:

**Para HTTP:**
1. Extrae el JWT del header `Authorization: Bearer <token>`
2. Valida la firma y expiración del token
3. Añade contexto de usuario a `request.state`:
   - `request.state.user_id`
   - `request.state.tenant_id`
   - `request.state.email`
   - `request.state.role`

**Para WebSocket:**
- Detecta `scope["type"] == "websocket"`
- Pasa la conexión directamente sin procesamiento (passthrough)
- La autenticación WebSocket se maneja en el endpoint vía query parameter `?token=xxx`

### Rutas Exentas de Autenticación

Las siguientes rutas no requieren autenticación JWT:

- `/health` - Health check
- `/metrics` - Métricas Prometheus
- `/docs`, `/redoc`, `/openapi.json` - Documentación API
- `/api/v1/auth/register` - Registro de usuarios
- `/api/v1/auth/login` - Login
- `/api/v1/auth/refresh` - Refresh token
- `/api/v1/ws` - WebSocket (auth manejada en endpoint)

### Rutas Protegidas

Usa el dependency `get_current_user` para rutas que requieren autenticación:

```python
from fastapi import Depends
from bff_service.api.dependencies import AuthCurrentUser, CurrentUser

@app.get("/api/v1/protected")
async def protected_route(user: CurrentUser = AuthCurrentUser):
    return {"message": f"Hola {user.email}"}
```

### Autenticación Opcional

Usa el dependency `get_current_user_optional` para rutas con autenticación opcional:

```python
from fastapi import Depends
from bff_service.api.dependencies import CurrentUserOptional

@app.get("/api/v1/public")
async def public_route(user: CurrentUserOptional):
    if user:
        return {"message": f"Hola {user.email}"}
    return {"message": "Hola anónimo"}
```

### Rutas Solo Admin

Usa el dependency `require_admin` para rutas solo administradores:

```python
from fastapi import Depends
from bff_service.api.dependencies import AdminUser

@app.delete("/api/v1/admin/users/{user_id}")
async def delete_user(user: AdminUser):
    return {"message": "Usuario eliminado"}
```

## Implementación Interna

### Servicio de Contraseñas (PasswordService)

```python
# src/bff_service/security/password.py
import bcrypt

class PasswordService:
    DEFAULT_ROUNDS = 12

    def __init__(self, rounds: int = DEFAULT_ROUNDS):
        self._rounds = rounds

    def hash(self, password: str) -> str:
        salt = bcrypt.gensalt(rounds=self._rounds)
        return bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')

    def verify(self, password: str, hashed_password: str) -> bool:
        return bcrypt.checkpw(password.encode('utf-8'), hashed_password.encode('utf-8'))
```

### Servicio JWT (JWTService)

```python
# src/bff_service/security/jwt.py
import jwt
from datetime import datetime, timedelta, UTC

class JWTService:
    def create_token_pair(self, user_id, tenant_id, email, role):
        access_token = self.create_access_token(user_id, tenant_id, email, role)
        refresh_token = self.create_refresh_token(user_id, tenant_id, email, role)
        return TokenPair(access_token=access_token, refresh_token=refresh_token, ...)
```

### Servicio de Autenticación (AuthService)

```python
# src/bff_service/services/auth_service.py
class AuthService:
    async def register_user(self, email, password, full_name=None, role="user"):
        # Hash password
        password_hash = self._password.hash(password)
        # Create user
        user = AuthUser(email=email, password_hash=password_hash, ...)
        # Commit and expunge to prevent cleared password from persisting
        await self._session.commit()
        self._session.expunge(user)
        user.password_hash = ""  # Safe to modify now
        return user
```

## Logging de Auditoría

Todos los eventos de autenticación se registran en la tabla `auth_audit_log`:

| Tipo de Evento | Descripción |
|----------------|-------------|
| `register` | Registro de usuario |
| `login` | Login exitoso |
| `__REDACTADO_PASSWORD_CHANGE__` | Intento de login fallido |
| `logout` | Revocación de token |
| `refresh` | Refresh de token |
| `password_change` | Cambio de contraseña |

Las entradas de auditoría incluyen:
- `user_id`: ID interno de usuario
- `tenant_id`: Tenant UUID
- `event_type`: Tipo de evento
- `event_status`: `success` o `failure`
- `ip_address`: IP del cliente (si está disponible)
- `user_agent`: User agent del cliente (si está disponible)
- `request_id`: ID de correlación (si está disponible)
- `metadata`: Datos adicionales del evento
- `occurred_at`: Timestamp del evento

## Tests

### Suite de Tests

```bash
cd /home/desarrollador/ProyectoMagicTCG/microservices/bff
pytest tests/test_auth_api.py -v
```

### Cobertura de Tests

| Categoría | Tests | Estado |
|-----------|-------|--------|
| Registro | 4 | ✅ Passing |
| Login | 4 | ✅ Passing |
| Token Refresh | 2 | ✅ Passing |
| Logout | 1 | ✅ Passing |
| Get Current User | 3 | ✅ Passing |
| Change Password | 3 | ✅ Passing |
| **Total** | **17** | ✅ **100%** |

## Mejores Prácticas de Seguridad

1. **Siempre usar HTTPS** en producción
2. **Nunca exponer la clave JWT** en logs o mensajes de error
3. **Usar claves secretas fuertes** (mínimo 32 caracteres, preferiblemente más)
4. **Rotar refresh tokens** en cada uso (implementado automáticamente)
5. **Revocar todos los tokens** al cambiar contraseña (implementado automáticamente)
6. **Configurar expiración apropiada** basado en requerimientos de seguridad
7. **Monitorear logs de auditoría** para actividad sospechosa

## Códigos de Error

| Código | Descripción | HTTP Status |
|--------|-------------|-------------|
| `user_already_exists` | Email ya registrado | 400 |
| `invalid_credentials` | Email o contraseña incorrectos | 401 |
| `user_inactive` | Cuenta de usuario inactiva | 401 |
| `__REDACTADO_AUTHORIZATION_DE_MICROSERVICES_BFF__` | Token inválido o expirado | 401 |
| `token_revoked` | Refresh token revocado | 401 |
| `user_not_found` | Usuario no encontrado | 404 |
| `auth_error` | Error genérico de autenticación | 500 |

## Mejoras Futuras

- Proveedores OAuth2 (Google, GitHub)
- Verificación de email
- Flujo de recuperación de contraseña
- Autenticación de dos factores (2FA)
- ~~Rate limiting en endpoints de autenticación~~ ✅ **IMPLEMENTADO**
- ~~Bloqueo de cuenta tras intentos fallidos~~ ✅ **IMPLEMENTADO**
- WebAuthn / FIDO2 support

## Notas de Seguridad

### Rate Limiting de Autenticación (NUEVO)

Los endpoints de registro y login están protegidos contra fuerza bruta:

- **Límite por IP**: 10 intentos fallidos por 15 minutos
- **Límite por Email**: 5 intentos fallidos por 15 minutos
- **Lockout temporal**: 1 hora tras exceder límites
- **Reset automático**: Contador de email se resetea tras login exitoso

```
HTTP 429 Too Many Requests
{
  "error": "Too many attempts. Please try again later.",
  "code": "rate_limit_exceeded"
}
```

### Validación de Contraseñas Mejorada (NUEVO)

El sistema ahora rechaza contraseñas que:

1. Están en la lista de contraseñas comunes (password, __REDACTADO_PASSWORDS__, __REDACTADO_PASSWORDS__, etc.)
2. Contienen patrones de teclado (asdfgh, __REDACTADO_PASSWORDS__, etc.)
3. Contienen patrones secuenciales (abc, 123, etc.)
4. Contienen caracteres repetidos (aaa, 111, etc.)
5. Contienen parte del email del usuario

Ejemplos de contraseñas rechazadas:
- ❌ `password` (común)
- ❌ `__REDACTADO_PASSWORD__` (contiene "123" secuencial)
- ❌ `qwerty123` (patrón de teclado)
- ❌ `johnny123` si email es `john@example.com` (contiene parte del email)

Ejemplos de contraseñas aceptadas:
- ✅ `__REDACTADO_PASSWORD__`
- ✅ `Tr0ub4dor&3`
- ✅ `MyV3ry$tr0ng!P@ssw0rd`

### Headers de Seguridad (NUEVO)

Todas las respuestas incluyen headers de seguridad:

```
Strict-Transport-Security: max-age=31536000; includeSubDomains; preload
Content-Security-Policy: default-src 'self'; ...
X-Content-Type-Options: nosniff
X-Frame-Options: SAMEORIGIN
X-XSS-Protection: 1; mode=block
Referrer-Policy: strict-origin-when-cross-origin
Permissions-Policy: geolocation=(), camera=(), ...
```

Para más detalles, ver [docs/12_SECURITY.md](12_SECURITY.md).
