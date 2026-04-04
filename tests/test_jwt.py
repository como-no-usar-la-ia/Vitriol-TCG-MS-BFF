"""Tests para el modulo JWT: creacion, validacion y edge cases."""

import hashlib
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import jwt as pyjwt
import pytest

from bff_service.security.jwt import (
    JWTService,
    TokenPair,
    TokenPayload,
    get_jwt_service,
)

# Secretos de test - nunca se usan en produccion
_TEST_SECRET = "__REDACTADO_TEST_SECRET__"
_ALT_SECRET = "__REDACTADO_ALT_SECRET__"


def _make_mock_settings(
    secret: str = _TEST_SECRET,
    algorithm: str = "HS256",
    access_minutes: int = 60,
    refresh_days: int = 30,
) -> MagicMock:
    """Crea un mock de Settings con valores por defecto configurables."""
    settings = MagicMock()
    settings.jwt_secret_key = secret
    settings.jwt_algorithm = algorithm
    settings.jwt_access_token_expire_minutes = access_minutes
    settings.jwt_refresh_token_expire_days = refresh_days
    return settings


# ---------------------------------------------------------------------------
# TokenPayload
# ---------------------------------------------------------------------------


class TestTokenPayload:
    """Tests para el modelo TokenPayload."""

    def test_user_id_property_convierte_sub_a_uuid(self) -> None:
        """La propiedad user_id debe convertir el claim sub a UUID."""
        uid = uuid4()
        payload = TokenPayload(
            sub=str(uid),
            tenant_id=str(uuid4()),
            email="correo-redactado@example.invalid",
            role="user",
            exp=int(datetime.now(UTC).timestamp()) + 300,
            iat=int(datetime.now(UTC).timestamp()),
            jti="__REDACTADO_TOKEN__",
        )
        assert payload.user_id == uid

    def test_tenant_id_uuid_property_convierte_tenant_id(self) -> None:
        """La propiedad tenant_id_uuid debe convertir tenant_id a UUID."""
        tid = uuid4()
        payload = TokenPayload(
            sub=str(uuid4()),
            tenant_id=str(tid),
            email="correo-redactado@example.invalid",
            role="user",
            exp=int(datetime.now(UTC).timestamp()) + 300,
            iat=int(datetime.now(UTC).timestamp()),
            jti="__REDACTADO_TOKEN__",
        )
        assert payload.tenant_id_uuid == tid

    def test_tipo_por_defecto_es_access(self) -> None:
        """El campo type debe ser 'access' por defecto."""
        payload = TokenPayload(
            sub=str(uuid4()),
            tenant_id=str(uuid4()),
            email="correo-redactado@example.invalid",
            role="user",
            exp=0,
            iat=0,
            jti="__REDACTADO_TOKEN__",
        )
        assert payload.type == "access"

    def test_tipo_refresh_asignable(self) -> None:
        """El campo type acepta 'refresh' cuando se especifica."""
        payload = TokenPayload(
            sub=str(uuid4()),
            tenant_id=str(uuid4()),
            email="correo-redactado@example.invalid",
            role="user",
            exp=0,
            iat=0,
            jti="__REDACTADO_TOKEN__",
            type="refresh",
        )
        assert payload.type == "refresh"

    def test_sub_invalido_lanza_error(self) -> None:
        """Un sub que no es UUID valido debe lanzar error al acceder user_id."""
        payload = TokenPayload(
            sub="no-es-uuid",
            tenant_id=str(uuid4()),
            email="correo-redactado@example.invalid",
            role="user",
            exp=0,
            iat=0,
            jti="__REDACTADO_TOKEN__",
        )
        with pytest.raises(ValueError):
            _ = payload.user_id


# ---------------------------------------------------------------------------
# TokenPair
# ---------------------------------------------------------------------------


class TestTokenPair:
    """Tests para el modelo TokenPair."""

    def test_campos_obligatorios(self) -> None:
        """TokenPair requiere access_token, refresh_token y expires_in."""
        pair = TokenPair(
            access_token="at",
            refresh_token="rt",
            expires_in=3600,
        )
        assert pair.access_token == "at"
        assert pair.refresh_token == "rt"
        assert pair.token_type == "bearer"
        assert pair.expires_in == 3600


# ---------------------------------------------------------------------------
# JWTService - Creacion de tokens
# ---------------------------------------------------------------------------


class TestJWTServiceCreateAccessToken:
    """Tests para create_access_token."""

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_crea_token_valido_decodificable(self, _mock: MagicMock) -> None:
        """El token creado debe ser decodificable con el mismo secreto."""
        svc = JWTService()
        uid = uuid4()
        tid = uuid4()
        token = svc.create_access_token(uid, tid, "user@test.com", "user")

        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])
        assert decoded["sub"] == str(uid)
        assert decoded["tenant_id"] == str(tid)
        assert decoded["email"] == "user@test.com"
        assert decoded["role"] == "user"
        assert decoded["type"] == "access"
        assert "exp" in decoded
        assert "iat" in decoded
        assert "jti" in decoded

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_tipo_acceso_por_defecto(self, _mock: MagicMock) -> None:
        """El claim type debe ser 'access'."""
        svc = JWTService()
        token = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid")

        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])
        assert decoded["type"] == "access"

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_expiracion_por_defecto_60_min(self, _mock: MagicMock) -> None:
        """Sin expires_delta, la expiracion debe ser access_minutes (60 min)."""
        svc = JWTService()
        before = datetime.now(UTC).replace(microsecond=0)
        token = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid")
        after = datetime.now(UTC)

        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])
        exp_dt = datetime.fromtimestamp(decoded["exp"], tz=UTC)
        # La expiracion debe estar cerca de now + 60 min
        expected_min = before + timedelta(minutes=60)
        expected_max = after + timedelta(minutes=60)
        assert expected_min <= exp_dt <= expected_max

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_expiracion_personalizada(self, _mock: MagicMock) -> None:
        """Con expires_delta, la expiracion debe respetar el delta."""
        svc = JWTService()
        delta = timedelta(minutes=5)
        before = datetime.now(UTC).replace(microsecond=0)
        token = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid", expires_delta=delta)

        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])
        exp_dt = datetime.fromtimestamp(decoded["exp"], tz=UTC)
        expected_min = before + delta
        expected_max = datetime.now(UTC) + delta
        assert expected_min <= exp_dt <= expected_max

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_jti_es_unico_por_token(self, _mock: MagicMock) -> None:
        """Cada token generado debe tener un jti diferente."""
        svc = JWTService()
        tokens = [
            svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid")
            for _ in range(50)
        ]
        jtis = [
            pyjwt.decode(t, _TEST_SECRET, algorithms=["HS256"])["jti"]
            for t in tokens
        ]
        assert len(set(jtis)) == 50, "Todos los jti deben ser unicos"

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_iat_es_timestamp_actual(self, _mock: MagicMock) -> None:
        """El claim iat debe estar cerca del momento de creacion."""
        svc = JWTService()
        before = int(datetime.now(UTC).timestamp())
        token = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid")
        after = int(datetime.now(UTC).timestamp())

        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])
        assert before <= decoded["iat"] <= after

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_role_admin(self, _mock: MagicMock) -> None:
        """El claim role debe reflejar el rol pasado por parametro."""
        svc = JWTService()
        token = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid", role="admin")

        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])
        assert decoded["role"] == "admin"


# ---------------------------------------------------------------------------
# JWTService - Refresh token
# ---------------------------------------------------------------------------


class TestJWTServiceCreateRefreshToken:
    """Tests para create_refresh_token."""

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_crea_refresh_token_decodificable(self, _mock: MagicMock) -> None:
        """El refresh token debe ser decodificable con type='refresh'."""
        svc = JWTService()
        uid = uuid4()
        tid = uuid4()
        token = svc.create_refresh_token(uid, tid, "user@test.com")

        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])
        assert decoded["sub"] == str(uid)
        assert decoded["tenant_id"] == str(tid)
        assert decoded["type"] == "refresh"

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_expiracion_por_defecto_30_dias(self, _mock: MagicMock) -> None:
        """Sin expires_delta, la expiracion debe ser refresh_days (30 dias)."""
        svc = JWTService()
        before = datetime.now(UTC).replace(microsecond=0)
        token = svc.create_refresh_token(uuid4(), uuid4(), "correo-redactado@example.invalid")

        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])
        exp_dt = datetime.fromtimestamp(decoded["exp"], tz=UTC)
        expected_min = before + timedelta(days=30)
        expected_max = datetime.now(UTC) + timedelta(days=30)
        assert expected_min <= exp_dt <= expected_max

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_expiracion_personalizada(self, _mock: MagicMock) -> None:
        """Con expires_delta, la expiracion del refresh debe respetarlo."""
        svc = JWTService()
        delta = timedelta(days=7)
        before = datetime.now(UTC).replace(microsecond=0)
        token = svc.create_refresh_token(uuid4(), uuid4(), "correo-redactado@example.invalid", expires_delta=delta)

        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])
        exp_dt = datetime.fromtimestamp(decoded["exp"], tz=UTC)
        expected_min = before + delta
        expected_max = datetime.now(UTC) + delta
        assert expected_min <= exp_dt <= expected_max

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_refresh_y_access_son_diferentes(self, _mock: MagicMock) -> None:
        """Access y refresh token para el mismo usuario deben ser cadenas distintas."""
        svc = JWTService()
        uid = uuid4()
        tid = uuid4()
        access = svc.create_access_token(uid, tid, "correo-redactado@example.invalid")
        refresh = svc.create_refresh_token(uid, tid, "correo-redactado@example.invalid")
        assert access != refresh


# ---------------------------------------------------------------------------
# JWTService - Token pair
# ---------------------------------------------------------------------------


class TestJWTServiceCreateTokenPair:
    """Tests para create_token_pair."""

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_retorna_token_pair(self, _mock: MagicMock) -> None:
        """Debe retornar una instancia de TokenPair con ambos tokens."""
        svc = JWTService()
        pair = svc.create_token_pair(uuid4(), uuid4(), "correo-redactado@example.invalid")

        assert isinstance(pair, TokenPair)
        assert pair.access_token
        assert pair.refresh_token
        assert pair.token_type == "bearer"
        assert pair.expires_in == 60 * 60  # 60 minutos * 60 segundos

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_access_y_refresh_tienen_tipos_correctos(self, _mock: MagicMock) -> None:
        """El access token debe ser tipo 'access' y el refresh tipo 'refresh'."""
        svc = JWTService()
        pair = svc.create_token_pair(uuid4(), uuid4(), "correo-redactado@example.invalid")

        access_decoded = pyjwt.decode(pair.access_token, _TEST_SECRET, algorithms=["HS256"])
        refresh_decoded = pyjwt.decode(pair.refresh_token, _TEST_SECRET, algorithms=["HS256"])
        assert access_decoded["type"] == "access"
        assert refresh_decoded["type"] == "refresh"

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_ambos_tokens_comparten_datos_usuario(self, _mock: MagicMock) -> None:
        """Ambos tokens deben tener los mismos claims de usuario."""
        uid = uuid4()
        tid = uuid4()
        svc = JWTService()
        pair = svc.create_token_pair(uid, tid, "user@test.com", "admin")

        access = pyjwt.decode(pair.access_token, _TEST_SECRET, algorithms=["HS256"])
        refresh = pyjwt.decode(pair.refresh_token, _TEST_SECRET, algorithms=["HS256"])

        for decoded in (access, refresh):
            assert decoded["sub"] == str(uid)
            assert decoded["tenant_id"] == str(tid)
            assert decoded["email"] == "user@test.com"
            assert decoded["role"] == "admin"

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings(access_minutes=15))
    def test_expires_in_refleja_configuracion(self, _mock: MagicMock) -> None:
        """expires_in debe ser access_minutes * 60."""
        svc = JWTService()
        pair = svc.create_token_pair(uuid4(), uuid4(), "correo-redactado@example.invalid")
        assert pair.expires_in == 15 * 60


# ---------------------------------------------------------------------------
# JWTService - Decodificacion
# ---------------------------------------------------------------------------


class TestJWTServiceDecodeToken:
    """Tests para decode_token."""

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_decodifica_token_valido(self, _mock: MagicMock) -> None:
        """Decodifica un token valido y retorna TokenPayload."""
        svc = JWTService()
        uid = uuid4()
        tid = uuid4()
        token = svc.create_access_token(uid, tid, "correo-redactado@example.invalid", "user")

        payload = svc.decode_token(token)

        assert isinstance(payload, TokenPayload)
        assert payload.sub == str(uid)
        assert payload.tenant_id == str(tid)
        assert payload.email == "correo-redactado@example.invalid"
        assert payload.role == "user"
        assert payload.type == "access"
        assert payload.jti

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_token_expirado_lanza_error(self, _mock: MagicMock) -> None:
        """Un token expirado debe lanzar InvalidTokenError."""
        svc = JWTService()
        token = svc.create_access_token(
            uuid4(), uuid4(), "correo-redactado@example.invalid",
            expires_delta=timedelta(seconds=-1),
        )
        with pytest.raises(pyjwt.InvalidTokenError):
            svc.decode_token(token)

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_token_con_secreto_equivocado_lanza_error(self, _mock: MagicMock) -> None:
        """Un token firmado con otro secreto debe lanzar InvalidTokenError."""
        svc = JWTService()
        token = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid")

        # Crear un servicio con secreto distinto
        alt_settings = _make_mock_settings(secret=_ALT_SECRET)
        with patch("bff_service.security.jwt.get_settings", return_value=alt_settings):
            svc_alt = JWTService()
            with pytest.raises(pyjwt.InvalidTokenError):
                svc_alt.decode_token(token)

    def test_token_malformado_lanza_error(self) -> None:
        """Un string que no es JWT debe lanzar InvalidTokenError."""
        with patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings()):
            svc = JWTService()
            with pytest.raises(pyjwt.InvalidTokenError):
                svc.decode_token("esto-no-es-un-jwt")

    def test_string_vacio_lanza_error(self) -> None:
        """Un string vacio debe lanzar InvalidTokenError."""
        with patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings()):
            svc = JWTService()
            with pytest.raises(pyjwt.InvalidTokenError):
                svc.decode_token("")

    def test_token_tamperado_lanza_error(self) -> None:
        """Modificar un byte del token debe invalidarlo."""
        with patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings()):
            svc = JWTService()
            token = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid")

            # Alterar un caracter en el medio del token
            tampered = token[:-5] + chr(ord(token[-5]) ^ 0x01) + token[-4:]
            with pytest.raises(pyjwt.InvalidTokenError):
                svc.decode_token(tampered)

    def test_payload_sin_claims___REDACTADO_AUTH__s_lanza_error(self) -> None:
        """Un token JWT que no tiene los claims __REDACTADO_AUTH__s por TokenPayload debe fallar."""
        with patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings()):
            svc = JWTService()
            # Codificar un payload incompleto (falta sub, tenant_id, etc.)
            incomplete_token = pyjwt.encode(
                {"exp": int(datetime.now(UTC).timestamp()) + 300},
                _TEST_SECRET,
                algorithm="HS256",
            )
            with pytest.raises(pyjwt.InvalidTokenError, match="Invalid token payload"):
                svc.decode_token(incomplete_token)


# ---------------------------------------------------------------------------
# JWTService - Validacion de access token
# ---------------------------------------------------------------------------


class TestJWTServiceValidateAccessToken:
    """Tests para validate_access_token."""

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_valida_access_token_correcto(self, _mock: MagicMock) -> None:
        """Un access token valido debe pasar la validacion."""
        svc = JWTService()
        uid = uuid4()
        token = svc.create_access_token(uid, uuid4(), "correo-redactado@example.invalid")

        payload = svc.validate_access_token(token)
        assert payload.type == "access"
        assert payload.sub == str(uid)

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_rechaza_refresh_token(self, _mock: MagicMock) -> None:
        """Un refresh token no debe pasar la validacion de access."""
        svc = JWTService()
        refresh = svc.create_refresh_token(uuid4(), uuid4(), "correo-redactado@example.invalid")

        with pytest.raises(pyjwt.InvalidTokenError, match="not an access token"):
            svc.validate_access_token(refresh)

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_rechaza_token_expirado(self, _mock: MagicMock) -> None:
        """Un access token expirado debe ser rechazado."""
        svc = JWTService()
        token = svc.create_access_token(
            uuid4(), uuid4(), "correo-redactado@example.invalid",
            expires_delta=timedelta(seconds=-1),
        )
        with pytest.raises(pyjwt.InvalidTokenError):
            svc.validate_access_token(token)


# ---------------------------------------------------------------------------
# JWTService - Validacion de refresh token
# ---------------------------------------------------------------------------


class TestJWTServiceValidateRefreshToken:
    """Tests para validate_refresh_token."""

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_valida_refresh_token_correcto(self, _mock: MagicMock) -> None:
        """Un refresh token valido debe pasar la validacion."""
        svc = JWTService()
        uid = uuid4()
        token = svc.create_refresh_token(uid, uuid4(), "correo-redactado@example.invalid")

        payload = svc.validate_refresh_token(token)
        assert payload.type == "refresh"
        assert payload.sub == str(uid)

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_rechaza_access_token(self, _mock: MagicMock) -> None:
        """Un access token no debe pasar la validacion de refresh."""
        svc = JWTService()
        access = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid")

        with pytest.raises(pyjwt.InvalidTokenError, match="not a refresh token"):
            svc.validate_refresh_token(access)

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_rechaza_token_expirado(self, _mock: MagicMock) -> None:
        """Un refresh token expirado debe ser rechazado."""
        svc = JWTService()
        token = svc.create_refresh_token(
            uuid4(), uuid4(), "correo-redactado@example.invalid",
            expires_delta=timedelta(seconds=-1),
        )
        with pytest.raises(pyjwt.InvalidTokenError):
            svc.validate_refresh_token(token)


# ---------------------------------------------------------------------------
# JWTService - hash_token
# ---------------------------------------------------------------------------


class TestJWTServiceHashToken:
    """Tests para el metodo estatico hash_token."""

    def test_hash_sha256_correcto(self) -> None:
        """El hash debe ser SHA256 del token."""
        token = "mi-super-token"
        expected = hashlib.sha256(token.encode()).hexdigest()

        assert JWTService.hash_token(token) == expected

    def test_hash_determinista(self) -> None:
        """El mismo input siempre produce el mismo hash."""
        token = "token-determinista"
        h1 = JWTService.hash_token(token)
        h2 = JWTService.hash_token(token)
        assert h1 == h2

    def test_hash_diferente_para_diferentes_inputs(self) -> None:
        """Tokens distintos deben producir hashes distintos."""
        h1 = JWTService.hash_token("token-a")
        h2 = JWTService.hash_token("token-b")
        assert h1 != h2

    def test_hash_string_vacio(self) -> None:
        """El hash de un string vacio debe ser SHA256 de vacio."""
        expected = hashlib.sha256(b"").hexdigest()
        assert JWTService.hash_token("") == expected

    def test_hash_largo_correcto(self) -> None:
        """El hash debe tener 64 caracteres hex (256 bits)."""
        result = JWTService.hash_token("algo")
        assert len(result) == 64
        # Todos caracteres hexadecimales
        assert all(c in "0123456789abcdef" for c in result)


# ---------------------------------------------------------------------------
# get_jwt_service - Singleton
# ---------------------------------------------------------------------------


class TestGetJwtService:
    """Tests para la funcion get_jwt_service."""

    def setup_method(self) -> None:
        """Resetea la variable global antes de cada test."""
        import bff_service.security.jwt as jwt_module
        jwt_module._jwt_service = None

    def test_retorna_instancia_jwt_service(self) -> None:
        """Debe retornar una instancia de JWTService."""
        with patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings()):
            svc = get_jwt_service()
            assert isinstance(svc, JWTService)

    def test_singleton_misma_instancia(self) -> None:
        """Llamadas sucesivas deben retornar la misma instancia."""
        with patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings()):
            svc1 = get_jwt_service()
            svc2 = get_jwt_service()
            assert svc1 is svc2

    def test_resetea_global_crea_nueva_instancia(self) -> None:
        """Si se resetea la global, la siguiente llamada crea una nueva instancia."""
        import bff_service.security.jwt as jwt_module

        with patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings()):
            svc1 = get_jwt_service()
            jwt_module._jwt_service = None
            svc2 = get_jwt_service()
            assert svc1 is not svc2


# ---------------------------------------------------------------------------
# Edge cases y casos limite
# ---------------------------------------------------------------------------


class TestJWTServiceEdgeCases:
    """Tests de edge cases para JWTService."""

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_email_muy_largo(self, _mock: MagicMock) -> None:
        """Un email muy largo debe ser aceptado sin error."""
        svc = JWTService()
        long_email = "a" * 500 + "@example.com"
        token = svc.create_access_token(uuid4(), uuid4(), long_email)
        decoded = svc.decode_token(token)
        assert decoded.email == long_email

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_role_personalizado(self, _mock: MagicMock) -> None:
        """Cualquier string como role debe ser aceptado."""
        svc = JWTService()
        token = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid", role="super-admin-moderador")
        decoded = svc.decode_token(token)
        assert decoded.role == "super-admin-moderador"

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_expiracion_en_el_borde(self, _mock: MagicMock) -> None:
        """Un token que expira exactamente ahora puede ser valido o invalido
        segun el margen de reloj de PyJWT. Este test verifica que no crashea."""
        svc = JWTService()
        # Expiracion en +1 segundo: debe pasar
        token = svc.create_access_token(
            uuid4(), uuid4(), "correo-redactado@example.invalid",
            expires_delta=timedelta(seconds=1),
        )
        payload = svc.decode_token(token)
        assert payload.sub  # No crashea y tiene datos

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_jti_largo_y_unico(self, _mock: MagicMock) -> None:
        """El jti generado debe ser un hex de 32 caracteres (16 bytes)."""
        svc = JWTService()
        token = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid")
        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])
        jti = decoded["jti"]
        assert len(jti) == 32
        assert all(c in "0123456789abcdef" for c in jti)

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_multiples_tokens_mismo_usuario_jtis_diferentes(self, _mock: MagicMock) -> None:
        """Tokens consecutivos para el mismo usuario deben tener jti diferente."""
        svc = JWTService()
        uid = uuid4()
        tid = uuid4()
        tokens = [svc.create_access_token(uid, tid, "correo-redactado@example.invalid") for _ in range(10)]
        jtis = [
            pyjwt.decode(t, _TEST_SECRET, algorithms=["HS256"])["jti"]
            for t in tokens
        ]
        assert len(set(jtis)) == 10

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_uuid_formato_en_claims(self, _mock: MagicMock) -> None:
        """Los claims sub y tenant_id deben ser strings de UUID validos."""
        svc = JWTService()
        uid = uuid4()
        tid = uuid4()
        token = svc.create_access_token(uid, tid, "correo-redactado@example.invalid")
        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS256"])

        # Verificar que son UUIDs validos parseandolos
        assert UUID(decoded["sub"]) == uid
        assert UUID(decoded["tenant_id"]) == tid

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_unicode_en_email(self, _mock: MagicMock) -> None:
        """Emails con caracteres unicode deben ser manejados correctamente."""
        svc = JWTService()
        token = svc.create_access_token(uuid4(), uuid4(), "usuario@municode.de")
        decoded = svc.decode_token(token)
        assert decoded.email == "usuario@municode.de"

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings(algorithm="HS384"))
    def test_algoritmo_hs384(self, _mock: MagicMock) -> None:
        """Debe funcionar con algoritmo HS384."""
        svc = JWTService()
        token = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid")
        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS384"])
        assert decoded["type"] == "access"

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings(algorithm="HS512"))
    def test_algoritmo_hs512(self, _mock: MagicMock) -> None:
        """Debe funcionar con algoritmo HS512."""
        svc = JWTService()
        token = svc.create_access_token(uuid4(), uuid4(), "correo-redactado@example.invalid")
        decoded = pyjwt.decode(token, _TEST_SECRET, algorithms=["HS512"])
        assert decoded["type"] == "access"

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_token_con_claims_adicionales_ignorados(self, _mock: MagicMock) -> None:
        """Si se decodifica un token con claims extra, decode_token ignora los extras."""
        svc = JWTService()
        # Crear un token con claims adicionales directamente
        extra_payload = {
            "sub": str(uuid4()),
            "tenant_id": str(uuid4()),
            "email": "correo-redactado@example.invalid",
            "role": "user",
            "exp": int((datetime.now(UTC) + timedelta(minutes=60)).timestamp()),
            "iat": int(datetime.now(UTC).timestamp()),
            "jti": "custom-jti",
            "type": "access",
            "extra_claim": "debe_ser_ignorado",
        }
        token = pyjwt.encode(extra_payload, _TEST_SECRET, algorithm="HS256")

        payload = svc.decode_token(token)
        assert payload.sub == extra_payload["sub"]
        # El claim extra no esta en el modelo pero no causa error
        assert isinstance(payload, TokenPayload)


# ---------------------------------------------------------------------------
# Flujo completo: creacion -> validacion -> datos
# ---------------------------------------------------------------------------


class TestJWTServiceFullFlow:
    """Tests de flujo completo: creacion, validacion y extraccion de datos."""

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_flujo_access_token_completo(self, _mock: MagicMock) -> None:
        """Flujo completo: crear access token -> validar -> extraer datos."""
        uid = uuid4()
        tid = uuid4()
        email = "flow@test.com"
        role = "admin"
        svc = JWTService()

        token = svc.create_access_token(uid, tid, email, role)
        payload = svc.validate_access_token(token)

        assert payload.user_id == uid
        assert payload.tenant_id_uuid == tid
        assert payload.email == email
        assert payload.role == role
        assert payload.type == "access"

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_flujo_refresh_token_completo(self, _mock: MagicMock) -> None:
        """Flujo completo: crear refresh token -> validar -> extraer datos."""
        uid = uuid4()
        tid = uuid4()
        email = "refresh-flow@test.com"
        svc = JWTService()

        token = svc.create_refresh_token(uid, tid, email)
        payload = svc.validate_refresh_token(token)

        assert payload.user_id == uid
        assert payload.tenant_id_uuid == tid
        assert payload.email == email
        assert payload.type == "refresh"

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_flujo_token_pair_completo(self, _mock: MagicMock) -> None:
        """Flujo completo con token pair: ambos tokens validos con datos correctos."""
        uid = uuid4()
        tid = uuid4()
        email = "pair@test.com"
        svc = JWTService()

        pair = svc.create_token_pair(uid, tid, email, "user")
        access_payload = svc.validate_access_token(pair.access_token)
        refresh_payload = svc.validate_refresh_token(pair.refresh_token)

        assert access_payload.user_id == uid
        assert refresh_payload.user_id == uid
        assert access_payload.jti != refresh_payload.jti

    @patch("bff_service.security.jwt.get_settings", return_value=_make_mock_settings())
    def test_hash_token_utilidad_para_revocacion(self, _mock: MagicMock) -> None:
        """Verifica que hash_token produce un valor estable para comparacion posterior."""
        svc = JWTService()
        token = svc.create_refresh_token(uuid4(), uuid4(), "correo-redactado@example.invalid")

        # Simular almacenamiento del hash para revocacion
        stored_hash = JWTService.hash_token(token)
        assert stored_hash == JWTService.hash_token(token)

        # Un token distinto tiene hash distinto
        other_token = svc.create_refresh_token(uuid4(), uuid4(), "correo-redactado@example.invalid")
        assert JWTService.hash_token(other_token) != stored_hash
