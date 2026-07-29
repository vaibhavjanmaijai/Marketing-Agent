import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.infrastructure.config.settings import Settings


class TestSettings(unittest.TestCase):
    def test_for_testing_does_not_require_env_vars(self):
        settings = Settings.for_testing()
        self.assertEqual(settings.environment, "test")
        self.assertTrue(settings.debug)
        self.assertGreaterEqual(len(settings.jwt_secret_key), 32)

    def test_for_testing_has_sensible_defaults(self):
        settings = Settings.for_testing()
        self.assertIn("postgresql+asyncpg", settings.database_url)
        self.assertIsInstance(settings.cors_allowed_origins, tuple)

    def test_settings_is_frozen(self):
        settings = Settings.for_testing()
        with self.assertRaises(Exception):
            settings.environment = "production"  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main(verbosity=2)
