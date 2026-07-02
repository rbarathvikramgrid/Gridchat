"""
test_security.py — Unit tests for app/core/security.py

UNIT TEST PRINCIPLES:
  - Test ONE thing per test function
  - No external dependencies (no DB, no network, no file system)
  - Fast (milliseconds per test)
  - Deterministic (same input → same output, always)

WHAT WE'RE TESTING:
  - Password hashing and verification (bcrypt)
  - JWT token creation and decoding
  - Edge cases: expired tokens, tampered tokens, invalid tokens

NAMING CONVENTION: test_<what>_<condition>_<expected_result>
  test_verify_password_wrong_password_returns_false
  Makes test failures self-documenting — the test name IS the documentation.
"""

import pytest
from datetime import timedelta

from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token,
)


# ── Password Tests ──────────────────────────────────────────────────────────

class TestPasswordHashing:
    """Group related tests in a class — keeps the test file organized."""

    def test_hash_password_returns_bcrypt_string(self):
        """Bcrypt hashes always start with $2b$ (bcrypt version identifier)."""
        hashed = hash_password("mypassword123")
        assert hashed.startswith("$2b$")

    def test_hash_password_same_input_different_output(self):
        """
        Two calls with same password → DIFFERENT hashes (because of random salt).
        This is critical: without salt, two users with same password have identical
        hashes → attacker cracks one → gets access to all.
        """
        hash1 = hash_password("samepassword")
        hash2 = hash_password("samepassword")
        assert hash1 != hash2  # different salts → different outputs

    def test_verify_password_correct_password_returns_true(self):
        """Correct password verifies successfully against its hash."""
        hashed = hash_password("correct_password")
        assert verify_password("correct_password", hashed) is True

    def test_verify_password_wrong_password_returns_false(self):
        """Wrong password does not verify."""
        hashed = hash_password("correct_password")
        assert verify_password("wrong_password", hashed) is False

    def test_verify_password_empty_string_returns_false(self):
        """Empty string is always wrong (unless that's the actual password, but we prevent it at schema level)."""
        hashed = hash_password("some_password")
        assert verify_password("", hashed) is False

    def test_hash_is_not_plaintext(self):
        """The hash should not contain the original password."""
        password = "mysecretpassword"
        hashed = hash_password(password)
        assert password not in hashed


# ── JWT Token Tests ──────────────────────────────────────────────────────────

class TestJWTTokens:

    def test_create_token_returns_string(self):
        """create_access_token returns a JWT string (3 dot-separated parts)."""
        token = create_access_token(data={"sub": "42"})
        parts = token.split(".")
        assert len(parts) == 3  # header.payload.signature

    def test_decode_valid_token_returns_payload(self):
        """
        Created token can be decoded and contains the original payload data.
        This is the round-trip test: encode → decode → same data.
        """
        token = create_access_token(data={"sub": "42"})
        payload = decode_access_token(token)
        assert payload is not None
        assert payload["sub"] == "42"

    def test_decode_expired_token_returns_none(self):
        """
        A token with negative expiry is immediately expired.
        decode_access_token should return None (not raise an exception).
        We return None so callers don't need try/except — just check None.
        """
        # timedelta(minutes=-1) → token expired 1 minute ago
        expired_token = create_access_token(
            data={"sub": "42"},
            expires_delta=timedelta(minutes=-1),
        )
        result = decode_access_token(expired_token)
        assert result is None

    def test_decode_tampered_token_returns_none(self):
        """
        If the payload is tampered with, the signature won't match → rejected.
        This is the core security guarantee of JWT.
        """
        token = create_access_token(data={"sub": "42"})
        # Tamper by changing last character of signature
        tampered = token[:-1] + ("0" if token[-1] != "0" else "1")
        result = decode_access_token(tampered)
        assert result is None

    def test_decode_random_string_returns_none(self):
        """Garbage input → None, not an exception."""
        result = decode_access_token("this.is.garbage")
        assert result is None

    def test_decode_empty_string_returns_none(self):
        """Empty string → None."""
        result = decode_access_token("")
        assert result is None

    def test_token_contains_expiry_claim(self):
        """Decoded token should have an 'exp' claim (expiry timestamp)."""
        token = create_access_token(data={"sub": "1"})
        payload = decode_access_token(token)
        assert "exp" in payload  # expiry claim is present

    def test_custom_expiry_is_respected(self):
        """Token with custom expiry should decode successfully within that window."""
        token = create_access_token(data={"sub": "1"}, expires_delta=timedelta(hours=1))
        payload = decode_access_token(token)
        assert payload is not None
        assert payload["sub"] == "1"
