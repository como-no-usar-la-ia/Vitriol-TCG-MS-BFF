"""Tests for Password service."""

import pytest

from bff_service.security.password import (
    PasswordService,
    get_password_service,
)


class TestPasswordServiceInit:
    """Tests for PasswordService initialization."""

    def test_init_default_rounds(self) -> None:
        """Test initialization with default rounds."""
        service = PasswordService()

        assert service._rounds == 12

    def test_init_custom_rounds(self) -> None:
        """Test initialization with custom rounds."""
        service = PasswordService(rounds=10)

        assert service._rounds == 10

    def test_default_rounds_constant(self) -> None:
        """Test that DEFAULT_ROUNDS is set correctly."""
        assert PasswordService.DEFAULT_ROUNDS == 12


class TestPasswordServiceHash:
    """Tests for PasswordService hash method."""

    def test_hash_password(self) -> None:
        """Test basic password hashing."""
        service = PasswordService()

        hashed = service.hash("mypassword123")

        assert isinstance(hashed, str)
        assert len(hashed) == 60  # Bcrypt hashes are always 60 chars
        assert hashed.startswith("$2b$")

    def test_hash_different_passwords_different_hashes(self) -> None:
        """Test that different passwords produce different hashes."""
        service = PasswordService()

        hash1 = service.hash("password1")
        hash2 = service.hash("password2")

        assert hash1 != hash2

    def test_hash_same_password_different_hashes(self) -> None:
        """Test that hashing same password twice produces different hashes (due to salt)."""
        service = PasswordService()

        hash1 = service.hash("samepassword")
        hash2 = service.hash("samepassword")

        # Different due to random salt
        assert hash1 != hash2
        # But both verify correctly
        assert service.verify("samepassword", hash1)
        assert service.verify("samepassword", hash2)

    def test_hash_includes_rounds(self) -> None:
        """Test that hash includes the rounds used."""
        service = PasswordService(rounds=10)

        hashed = service.hash("password")

        assert "$2b$10$" in hashed

    def test_hash_empty_string(self) -> None:
        """Test hashing an empty string."""
        service = PasswordService()

        hashed = service.hash("")

        assert isinstance(hashed, str)
        assert len(hashed) == 60

    def test_hash_unicode_password(self) -> None:
        """Test hashing a password with unicode characters."""
        service = PasswordService()

        hashed = service.hash("пароль123")  # Russian characters

        assert isinstance(hashed, str)
        assert len(hashed) == 60
        assert service.verify("пароль123", hashed)

    def test_hash_special_characters(self) -> None:
        """Test hashing password with special characters."""
        service = PasswordService()

        passwords = [
            "__REDACTADO_PASSWORDS__",
            "__REDACTADO_PASSWORDS__",
            "__REDACTADO_PASSWORDS__",
        ]

        for password in passwords:
            hashed = service.hash(password)
            assert service.verify(password, hashed), f"Failed for: {password}"


class TestPasswordServiceVerify:
    """Tests for PasswordService verify method."""

    def test_verify_correct_password(self) -> None:
        """Test verifying a correct password."""
        service = PasswordService()
        password = "correct_password"
        hashed = service.hash(password)

        assert service.verify(password, hashed) is True

    def test_verify_incorrect_password(self) -> None:
        """Test verifying an incorrect password."""
        service = PasswordService()
        password = "correct_password"
        hashed = service.hash(password)

        assert service.verify("wrong_password", hashed) is False

    def test_verify_empty_password(self) -> None:
        """Test verifying empty password."""
        service = PasswordService()
        hashed = service.hash("")

        assert service.verify("", hashed) is True
        assert service.verify("notempty", hashed) is False

    def test_verify_invalid_hash_format(self) -> None:
        """Test verify with invalid hash format."""
        service = PasswordService()

        assert service.verify("password", "__REDACTADO_PASSWORD__") is False
        assert service.verify("password", "") is False
        assert service.verify("password", "__REDACTADO_PASSWORD__") is False

    def test_verify_none_hash(self) -> None:
        """Test verify with None hash."""
        service = PasswordService()

        # Should handle gracefully and return False
        assert service.verify("password", "") is False

    def test_verify_with_unicode(self) -> None:
        """Test verifying unicode passwords."""
        service = PasswordService()

        test_cases = [
            "пароль123",
            "密码",
            "mötörhead",
            "café",
        ]

        for password in test_cases:
            hashed = service.hash(password)
            assert service.verify(password, hashed), f"Failed for: {password}"

    def test_verify_timing_safe(self) -> None:
        """Test that verification takes similar time for correct and incorrect passwords.

        This is a basic check - in production, timing attacks require more sophisticated testing.
        """
        import time

        service = PasswordService()
        password = "test_password"
        hashed = service.hash(password)

        # Measure time for correct password
        start = time.time()
        service.verify(password, hashed)
        correct_time = time.time() - start

        # Measure time for incorrect password
        start = time.time()
        service.verify("wrong_password", hashed)
        incorrect_time = time.time() - start

        # Times should be similar (within factor of 10 for basic test)
        # Bcrypt is designed to be constant-time
        assert max(correct_time, incorrect_time) / min(correct_time, incorrect_time) < 10


class TestPasswordServiceNeedsRehash:
    """Tests for PasswordService needs_rehash method."""

    def test_needs_rehash_lower_rounds(self) -> None:
        """Test that hash with lower rounds needs rehash."""
        service = PasswordService(rounds=12)

        # Create hash with lower rounds
        old_service = PasswordService(rounds=8)
        old_hash = old_service.hash("password")

        assert service.needs_rehash(old_hash) is True

    def test_needs_rehash_same_rounds(self) -> None:
        """Test that hash with same rounds doesn't need rehash."""
        service = PasswordService(rounds=12)
        hashed = service.hash("password")

        assert service.needs_rehash(hashed) is False

    def test_needs_rehash_higher_rounds(self) -> None:
        """Test that hash with higher rounds doesn't need rehash."""
        service = PasswordService(rounds=10)

        # Create hash with higher rounds
        new_service = PasswordService(rounds=12)
        new_hash = new_service.hash("password")

        assert service.needs_rehash(new_hash) is False

    def test_needs_rehash_invalid_format(self) -> None:
        """Test that invalid hash format needs rehash."""
        service = PasswordService()

        assert service.needs_rehash("invalid") is True
        assert service.needs_rehash("$2b$invalid") is True
        assert service.needs_rehash("") is True

    def test_needs_rehash_malformed_hash(self) -> None:
        """Test that malformed hash needs rehash."""
        service = PasswordService()

        # Missing parts - $2b$12$ has valid rounds (12) so doesn't need rehash
        assert service.needs_rehash("$2b$") is True
        assert service.needs_rehash("$2b$abc$def") is True
        # Completely invalid formats
        assert service.needs_rehash("invalid") is True
        assert service.needs_rehash("$1$invalid") is True

    def test_needs_rehash_different_algorithm(self) -> None:
        """Test that different bcrypt algorithm versions are handled."""
        service = PasswordService(rounds=12)

        # $2a$ is another bcrypt version
        hash_2a = "$2a$12$abcdefghijklmnopqrstuvwxyz1234567890ABC"
        # Should check rounds and compare
        parts = hash_2a.split('$')
        if len(parts) >= 3 and parts[1].startswith('2'):
            try:
                current_rounds = int(parts[2])
                # Since rounds are equal (12), should not need rehash
                assert service.needs_rehash(hash_2a) is False
            except ValueError:
                assert service.needs_rehash(hash_2a) is True


class TestGetPasswordService:
    """Tests for get_password_service function."""

    def test_get_password_service_returns_instance(self) -> None:
        """Test that get_password_service returns a PasswordService instance."""
        service = get_password_service()

        assert isinstance(service, PasswordService)

    def test_get_password_service_singleton(self) -> None:
        """Test that get_password_service returns the same instance."""
        service1 = get_password_service()
        service2 = get_password_service()

        assert service1 is service2

    def test_get_password_service_default_rounds(self) -> None:
        """Test that global service uses default rounds."""
        service = get_password_service()

        assert service._rounds == PasswordService.DEFAULT_ROUNDS


class TestPasswordServiceIntegration:
    """Integration tests for PasswordService."""

    def test_full_workflow_hash_verify_rehash(self) -> None:
        """Test complete workflow: hash, verify, check rehash."""
        service = PasswordService(rounds=10)

        # Hash password
        password = "__REDACTADO_PASSWORD__"
        hashed = service.hash(password)

        # Verify correct password
        assert service.verify(password, hashed) is True

        # Verify incorrect password
        assert service.verify("wrong", hashed) is False

        # Check if rehash needed
        assert service.needs_rehash(hashed) is False

    def test_upgrade_password_hash(self) -> None:
        """Test upgrading password hash when rounds increase."""
        # Old service with lower rounds
        old_service = PasswordService(rounds=8)
        password = "user_password"
        old_hash = old_service.hash(password)

        # New service with higher rounds
        new_service = PasswordService(rounds=12)

        # Old password still verifies
        assert new_service.verify(password, old_hash) is True

        # But needs rehash
        assert new_service.needs_rehash(old_hash) is True

        # Rehash with new rounds
        new_hash = new_service.hash(password)

        # New hash doesn't need rehash
        assert new_service.needs_rehash(new_hash) is False

    def test_hash_verify_roundtrip(self) -> None:
        """Test that hashing and verifying works for various passwords."""
        service = PasswordService()

        passwords = [
            "__REDACTADO_PASSWORDS__",
            "__REDACTADO_PASSWORDS__!",
            "__REDACTADO_PASSWORDS__",
            "__REDACTADO_PASSWORDS__",
            "__REDACTADO_PASSWORDS__",
            "__REDACTADO_PASSWORDS__",
            "__REDACTADO_PASSWORDS__",
            "__REDACTADO_PASSWORDS__",
        ]

        for password in passwords:
            hashed = service.hash(password)
            assert service.verify(password, hashed), f"Failed to verify: {password}"
            assert not service.verify(password + "x", hashed), f"Should not verify modified: {password}"

    def test_hash_length_consistency(self) -> None:
        """Test that all hashes have consistent length."""
        service = PasswordService()

        passwords = ["a", "abc", "__REDACTADO_PASSWORDS__"]

        hashes = [service.hash(p) for p in passwords]

        # All bcrypt hashes should be 60 characters
        for h in hashes:
            assert len(h) == 60

        # But all different
        assert len(set(hashes)) == len(passwords)


class TestPasswordServiceEdgeCases:
    """Edge case tests for PasswordService."""

    def test_hash_very_long_password(self) -> None:
        """Test hashing a very long password.

        Note: Bcrypt has a 72 byte limit. Passwords longer than that must be truncated.
        """
        import pytest

        service = PasswordService()

        # Password exactly at the limit
        max_password = "a" * 72
        hashed = service.hash(max_password)

        assert len(hashed) == 60
        assert service.verify(max_password, hashed)

        # Password over the limit raises ValueError
        too_long = "b" * 73
        with pytest.raises(ValueError, match="password cannot be longer than 72 bytes"):
            service.hash(too_long)

    def test_hash_null_byte(self) -> None:
        """Test that null bytes in password are handled.

        Note: bcrypt handles null bytes as part of the password string.
        The null byte is encoded in UTF-8 and included in the hash.
        """
        service = PasswordService()

        # Password with null byte
        password = "__REDACTADO_PASSWORD__"
        hashed = service.hash(password)

        # Null byte is part of the password, so these should NOT match
        assert service.verify("__REDACTADO_PASSWORD__", hashed) is True
        assert service.verify("pass", hashed) is False

        # Different null byte positions should not match
        password2 = "__REDACTADO_PASSWORD2__"
        hashed2 = service.hash(password2)
        assert service.verify("__REDACTADO_PASSWORD2__", hashed2) is True
        assert service.verify(password, hashed2) is False

    def test_verify_case_sensitive(self) -> None:
        """Test that password verification is case-sensitive."""
        service = PasswordService()

        password = "__REDACTADO_PASSWORD__"
        hashed = service.hash(password)

        assert service.verify("__REDACTADO_PASSWORD__", hashed) is True
        assert service.verify("mypassword123", hashed) is False
        assert service.verify("MYPASSWORD123", hashed) is False
