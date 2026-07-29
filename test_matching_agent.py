"""
Tests for HmacTokenService and Pbkdf2PasswordHasher
(src/infrastructure/fakes/system_adapters.py). These had been manually
verified ad-hoc earlier in this project's development but never had a
permanent test file - this closes that gap, and includes a regression
test for a real bug caught and fixed in this pass: verify_token crashed
with an unhandled AttributeError on non-string input (e.g. None) instead
of raising the expected AuthenticationError.
"""
import base64
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.domain.exceptions import AuthenticationError
from src.infrastructure.fakes.system_adapters import HmacTokenService, Pbkdf2PasswordHasher


class TestHmacTokenService(unittest.TestCase):
    def setUp(self):
        self.ts = HmacTokenService(secret_key="a" * 32)

    def test_rejects_short_secret_key(self):
        with self.assertRaises(ValueError):
            HmacTokenService(secret_key="too-short")

    def test_issue_and_verify_access_token(self):
        token = self.ts.issue_access_token("user-1", {"role": "admin"}, 3600)
        claims = self.ts.verify_token(token)
        self.assertEqual(claims["sub"], "user-1")
        self.assertEqual(claims["role"], "admin")
        self.assertEqual(claims["type"], "access")

    def test_issue_and_verify_refresh_token_with_claims(self):
        token = self.ts.issue_refresh_token("user-1", 86400, claims={"tenant_id": "t-1"})
        claims = self.ts.verify_token(token)
        self.assertEqual(claims["type"], "refresh")
        self.assertEqual(claims["tenant_id"], "t-1")

    def test_refresh_token_without_claims_defaults_to_empty(self):
        token = self.ts.issue_refresh_token("user-1", 86400)
        claims = self.ts.verify_token(token)
        self.assertEqual(claims["sub"], "user-1")
        self.assertNotIn("tenant_id", claims)

    def test_expired_token_rejected(self):
        token = self.ts.issue_access_token("user-1", {}, expires_in_seconds=-10)
        with self.assertRaises(AuthenticationError):
            self.ts.verify_token(token)

    def test_tampered_signature_rejected(self):
        token = self.ts.issue_access_token("user-1", {}, 3600)
        header_b64, payload_b64, _ = token.split(".")
        fake_sig = base64.urlsafe_b64encode(b"x" * 32).decode().rstrip("=")
        tampered = f"{header_b64}.{payload_b64}.{fake_sig}"
        with self.assertRaises(AuthenticationError):
            self.ts.verify_token(tampered)

    def test_garbage_signature_rejected_cleanly(self):
        token = self.ts.issue_access_token("user-1", {}, 3600)
        header_b64, payload_b64, _ = token.split(".")
        garbage = f"{header_b64}.{payload_b64}.not-valid-base64!!!"
        with self.assertRaises(AuthenticationError):
            self.ts.verify_token(garbage)

    def test_wrong_secret_cannot_verify(self):
        token = self.ts.issue_access_token("user-1", {}, 3600)
        other_ts = HmacTokenService(secret_key="b" * 32)
        with self.assertRaises(AuthenticationError):
            other_ts.verify_token(token)

    def test_malformed_structure_rejected(self):
        for bad_token in ["", "not.a.token", "a.b", "a.b.c.d", "...", "..", "."]:
            with self.assertRaises(AuthenticationError):
                self.ts.verify_token(bad_token)

    def test_non_string_input_rejected_cleanly_not_crash(self):
        """Regression test: verify_token used to raise an unhandled
        AttributeError on non-string input instead of AuthenticationError -
        this would have surfaced as a 500 at the API layer instead of a
        clean 401 if a None/malformed credential ever reached this far."""
        for bad_input in [None, 123, [], {}, True, b"a.b.c"]:
            with self.assertRaises(AuthenticationError):
                self.ts.verify_token(bad_input)

    def test_unicode_garbage_rejected_cleanly(self):
        with self.assertRaises(AuthenticationError):
            self.ts.verify_token("🎉.🎉.🎉")

    def test_access_token_used_as_refresh_has_correct_type_claim(self):
        """verify_token itself doesn't enforce type - that's the caller's
        job (see RefreshTokenUseCase checking claims["type"] == "refresh")
        - this test documents that verify_token's contract is purely
        signature/expiry validation, not semantic token-type enforcement."""
        access_token = self.ts.issue_access_token("user-1", {}, 3600)
        claims = self.ts.verify_token(access_token)
        self.assertEqual(claims["type"], "access")


class TestPbkdf2PasswordHasher(unittest.TestCase):
    def setUp(self):
        self.hasher = Pbkdf2PasswordHasher()

    def test_hash_and_verify_correct_password(self):
        hashed = self.hasher.hash("correct-password-123")
        self.assertTrue(self.hasher.verify("correct-password-123", hashed))

    def test_verify_rejects_wrong_password(self):
        hashed = self.hasher.hash("correct-password-123")
        self.assertFalse(self.hasher.verify("wrong-password", hashed))

    def test_hash_is_never_plaintext(self):
        plain = "my-secret-password"
        hashed = self.hasher.hash(plain)
        self.assertNotEqual(hashed, plain)
        self.assertNotIn(plain, hashed)

    def test_same_password_produces_different_hashes(self):
        """Salting must differ per call, or identical passwords would
        produce identical hashes - a real-world signal for credential
        stuffing / hash-table attacks."""
        h1 = self.hasher.hash("same-password")
        h2 = self.hasher.hash("same-password")
        self.assertNotEqual(h1, h2)
        self.assertTrue(self.hasher.verify("same-password", h1))
        self.assertTrue(self.hasher.verify("same-password", h2))

    def test_verify_rejects_malformed_hash_cleanly(self):
        for bad_hash in ["", "not-a-hash", "a$b$c", "pbkdf2_sha256$abc$def"]:
            self.assertFalse(self.hasher.verify("anything", bad_hash))

    def test_verify_rejects_wrong_algorithm_prefix(self):
        self.assertFalse(self.hasher.verify("pw", "bcrypt$10$salt$hash"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
