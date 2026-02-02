"""Password hashing and verification service."""

import bcrypt


class PasswordService:
    """Service for hashing and verifying passwords using bcrypt.

    Uses bcrypt directly with a work factor of 12.
    """

    # Default work factor (cost factor)
    # Each increment doubles the time required to hash
    DEFAULT_ROUNDS = 12

    def __init__(self, rounds: int = DEFAULT_ROUNDS) -> None:
        """Initialize password service with bcrypt.

        Args:
            rounds: Work factor for bcrypt (default 12). Higher = more secure but slower.
                    Recommended: 12-14 for production (takes ~250ms-1s per hash on modern hardware).
        """
        self._rounds = rounds

    def hash(self, password: str) -> str:
        """Hash a password using bcrypt.

        Args:
            password: Plain text password

        Returns:
            Hashed password string (includes salt and algorithm info)

        Note:
            Bcrypt automatically includes salt in the hash.
            The hash format is: $2b$[rounds]$[salt][hash]
        """
        # Generate salt with specified rounds
        salt = bcrypt.gensalt(rounds=self._rounds)
        # Hash the password
        hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
        # Return as string for database storage
        return hashed.decode('utf-8')

    def verify(self, password: str, hashed_password: str) -> bool:
        """Verify a password against a hashed password.

        Args:
            password: Plain text password to verify
            hashed_password: Hashed password to compare against (from database)

        Returns:
            True if password matches, False otherwise

        Note:
            This function is timing-attack resistant.
        """
        try:
            return bcrypt.checkpw(password.encode('utf-8'), hashed_password.encode('utf-8'))
        except (ValueError, TypeError):
            # Invalid hash format
            return False

    def needs_rehash(self, hashed_password: str) -> bool:
        """Check if a password hash needs to be rehashed.

        This is useful when the work factor is increased.

        Args:
            hashed_password: Hashed password to check

        Returns:
            True if the hash should be regenerated, False otherwise
        """
        try:
            # Extract rounds from the hash
            # Hash format: $2b$[rounds]$[salt][hash]
            parts = hashed_password.split('$')
            if len(parts) >= 3 and parts[1].startswith('2'):
                try:
                    current_rounds = int(parts[2])
                    return current_rounds < self._rounds
                except ValueError:
                    # Invalid format, needs rehash
                    return True
        except (AttributeError, IndexError):
            pass
        # If we can't parse it, it needs rehash
        return True


# Global service instance
_password_service: PasswordService | None = None


def get_password_service() -> PasswordService:
    """Get the global password service instance."""
    global _password_service
    if _password_service is None:
        _password_service = PasswordService()
    return _password_service
