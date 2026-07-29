import asyncio
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests.unit.harness import build_harness

from src.application.dto.auth_dto import CreateUserRequestDTO, LoginRequestDTO, RefreshRequestDTO
from src.application.use_cases.auth.login_use_case import LoginUseCase
from src.application.use_cases.auth.token_and_user_use_cases import (
    CreateUserUseCase,
    RefreshTokenUseCase,
)
from src.domain.entities import BillingPlan, Tenant, TenantStatus, User
from src.domain.exceptions import (
    AuthenticationError,
    AuthorizationError,
    EntityAlreadyExistsError,
    QuotaExceededError,
)
from src.domain.value_objects import BrandingConfig, Email, UserRole


def _run(coro):
    return asyncio.run(coro)


def _build_login_uc(h):
    return LoginUseCase(
        user_repo=h.user_repo, tenant_repo=h.tenant_repo, audit_repo=h.audit_repo,
        password_hasher=h.password_hasher, token_service=h.token_service, cache=h.cache,
    )


class TestLoginUseCase(unittest.TestCase):
    def test_super_admin_login_success(self):
        h = build_harness()
        hashed = h.password_hasher.hash("SuperSecret123!")
        admin = User.create(Email("admin@platform.com"), "Super Admin", UserRole.SUPER_ADMIN, hashed, None)
        _run(h.user_repo.save(admin))

        uc = _build_login_uc(h)
        response = _run(uc.execute(LoginRequestDTO(email="admin@platform.com", password="SuperSecret123!")))
        self.assertEqual(response.role, UserRole.SUPER_ADMIN)
        self.assertIsNone(response.tenant_id)
        self.assertTrue(len(response.access_token) > 20)

    def test_tenant_scoped_login_success(self):
        h = build_harness()
        tenant = Tenant.create("Apna Mestri", "apna-mestri", BrandingConfig("Apna Mestri", "#112233", "#ffffff"))
        tenant.transition_to(TenantStatus.ACTIVE)
        _run(h.tenant_repo.save(tenant))
        hashed = h.password_hasher.hash("Passw0rd!")
        user = User.create(Email("owner@apnamestri.com"), "Owner", UserRole.TENANT_ADMIN, hashed, tenant.id)
        _run(h.user_repo.save(user))

        uc = _build_login_uc(h)
        response = _run(uc.execute(LoginRequestDTO(
            email="owner@apnamestri.com", password="Passw0rd!", tenant_slug="apna-mestri"
        )))
        self.assertEqual(response.tenant_id, tenant.id.value)

    def test_wrong_password_rejected(self):
        h = build_harness()
        hashed = h.password_hasher.hash("CorrectPassword1!")
        admin = User.create(Email("admin@platform.com"), "Admin", UserRole.SUPER_ADMIN, hashed, None)
        _run(h.user_repo.save(admin))

        uc = _build_login_uc(h)
        with self.assertRaises(AuthenticationError):
            _run(uc.execute(LoginRequestDTO(email="admin@platform.com", password="WrongPassword")))

    def test_nonexistent_user_rejected_same_as_wrong_password(self):
        h = build_harness()
        uc = _build_login_uc(h)
        with self.assertRaises(AuthenticationError):
            _run(uc.execute(LoginRequestDTO(email="ghost@nowhere.com", password="whatever")))

    def test_suspended_tenant_blocks_login(self):
        h = build_harness()
        tenant = Tenant.create("X Co", "x-co", BrandingConfig("X", "#000000", "#ffffff"))
        tenant.transition_to(TenantStatus.ACTIVE)
        tenant.transition_to(TenantStatus.SUSPENDED)
        _run(h.tenant_repo.save(tenant))
        hashed = h.password_hasher.hash("Pass123!")
        user = User.create(Email("u@x.com"), "U", UserRole.TENANT_ADMIN, hashed, tenant.id)
        _run(h.user_repo.save(user))

        uc = _build_login_uc(h)
        with self.assertRaises(AuthenticationError):
            _run(uc.execute(LoginRequestDTO(email="u@x.com", password="Pass123!", tenant_slug="x-co")))

    def test_brute_force_lockout_after_max_attempts(self):
        h = build_harness()
        hashed = h.password_hasher.hash("RealPassword1!")
        admin = User.create(Email("admin@platform.com"), "Admin", UserRole.SUPER_ADMIN, hashed, None)
        _run(h.user_repo.save(admin))
        uc = _build_login_uc(h)

        for _ in range(5):
            with self.assertRaises(AuthenticationError):
                _run(uc.execute(LoginRequestDTO(email="admin@platform.com", password="wrong")))

        # 6th attempt (even with correct password) should be rate-limited
        with self.assertRaises(QuotaExceededError):
            _run(uc.execute(LoginRequestDTO(email="admin@platform.com", password="RealPassword1!")))

    def test_successful_login_resets_rate_limit_counter(self):
        h = build_harness()
        hashed = h.password_hasher.hash("RealPassword1!")
        admin = User.create(Email("admin@platform.com"), "Admin", UserRole.SUPER_ADMIN, hashed, None)
        _run(h.user_repo.save(admin))
        uc = _build_login_uc(h)

        _run(uc.execute(LoginRequestDTO(email="admin@platform.com", password="RealPassword1!")))
        # After success, counter is cleared - 4 more failures should still
        # be within the limit (not blocked by leftover count).
        for _ in range(4):
            with self.assertRaises(AuthenticationError):
                _run(uc.execute(LoginRequestDTO(email="admin@platform.com", password="wrong")))


class TestRefreshTokenUseCase(unittest.TestCase):
    def test_refresh_issues_new_valid_access_token(self):
        h = build_harness()
        hashed = h.password_hasher.hash("Passw0rd!")
        admin = User.create(Email("admin@platform.com"), "Admin", UserRole.SUPER_ADMIN, hashed, None)
        _run(h.user_repo.save(admin))

        login_uc = _build_login_uc(h)
        login_response = _run(login_uc.execute(LoginRequestDTO(email="admin@platform.com", password="Passw0rd!")))

        refresh_uc = RefreshTokenUseCase(user_repo=h.user_repo, token_service=h.token_service)
        refreshed = _run(refresh_uc.execute(RefreshRequestDTO(refresh_token=login_response.refresh_token)))
        self.assertEqual(refreshed.user_id, admin.id.value)
        claims = h.token_service.verify_token(refreshed.access_token)
        self.assertEqual(claims["sub"], admin.id.value)

    def test_refresh_rejects_access_token_used_as_refresh(self):
        h = build_harness()
        hashed = h.password_hasher.hash("Passw0rd!")
        admin = User.create(Email("admin@platform.com"), "Admin", UserRole.SUPER_ADMIN, hashed, None)
        _run(h.user_repo.save(admin))
        login_uc = _build_login_uc(h)
        login_response = _run(login_uc.execute(LoginRequestDTO(email="admin@platform.com", password="Passw0rd!")))

        refresh_uc = RefreshTokenUseCase(user_repo=h.user_repo, token_service=h.token_service)
        with self.assertRaises(AuthenticationError):
            _run(refresh_uc.execute(RefreshRequestDTO(refresh_token=login_response.access_token)))

    def test_refresh_rejects_deactivated_user(self):
        h = build_harness()
        hashed = h.password_hasher.hash("Passw0rd!")
        admin = User.create(Email("admin@platform.com"), "Admin", UserRole.SUPER_ADMIN, hashed, None)
        _run(h.user_repo.save(admin))
        login_uc = _build_login_uc(h)
        login_response = _run(login_uc.execute(LoginRequestDTO(email="admin@platform.com", password="Passw0rd!")))

        admin.deactivate()
        _run(h.user_repo.save(admin))

        refresh_uc = RefreshTokenUseCase(user_repo=h.user_repo, token_service=h.token_service)
        with self.assertRaises(AuthenticationError):
            _run(refresh_uc.execute(RefreshRequestDTO(refresh_token=login_response.refresh_token)))


class TestCreateUserUseCase(unittest.TestCase):
    def _make_tenant_and_admin(self, h):
        tenant = Tenant.create("Apna Mestri", "apna-mestri", BrandingConfig("Apna Mestri", "#112233", "#ffffff"))
        tenant.transition_to(TenantStatus.ACTIVE)
        tenant.upgrade_plan(BillingPlan.STARTER)
        _run(h.tenant_repo.save(tenant))
        hashed = h.password_hasher.hash("AdminPass1!")
        admin = User.create(Email("admin@apnamestri.com"), "Admin", UserRole.TENANT_ADMIN, hashed, tenant.id)
        _run(h.user_repo.save(admin))
        return tenant, admin

    def test_tenant_admin_can_create_user(self):
        h = build_harness()
        tenant, admin = self._make_tenant_and_admin(h)
        uc = CreateUserUseCase(h.user_repo, h.tenant_repo, h.audit_repo, h.password_hasher)

        new_user = _run(uc.execute(
            CreateUserRequestDTO(
                acting_user_id=admin.id.value, tenant_id=tenant.id.value,
                email="ops@apnamestri.com", full_name="Ops Person",
                password="OpsPass1!", role=UserRole.TENANT_AGENT_OPERATOR,
            ),
            acting_user=admin,
        ))
        self.assertEqual(new_user.email, Email("ops@apnamestri.com"))
        self.assertNotEqual(new_user.password_hash, "OpsPass1!")  # never store plaintext

    def test_viewer_cannot_create_user(self):
        h = build_harness()
        tenant, _ = self._make_tenant_and_admin(h)
        hashed = h.password_hasher.hash("ViewerPass1!")
        viewer = User.create(Email("viewer@apnamestri.com"), "Viewer", UserRole.TENANT_VIEWER, hashed, tenant.id)
        _run(h.user_repo.save(viewer))

        uc = CreateUserUseCase(h.user_repo, h.tenant_repo, h.audit_repo, h.password_hasher)
        with self.assertRaises(AuthorizationError):
            _run(uc.execute(
                CreateUserRequestDTO(
                    acting_user_id=viewer.id.value, tenant_id=tenant.id.value,
                    email="x@apnamestri.com", full_name="X", password="Pass1!",
                    role=UserRole.TENANT_VIEWER,
                ),
                acting_user=viewer,
            ))

    def test_duplicate_email_rejected(self):
        h = build_harness()
        tenant, admin = self._make_tenant_and_admin(h)
        uc = CreateUserUseCase(h.user_repo, h.tenant_repo, h.audit_repo, h.password_hasher)
        dto = CreateUserRequestDTO(
            acting_user_id=admin.id.value, tenant_id=tenant.id.value,
            email="dup@apnamestri.com", full_name="Dup", password="Pass1!",
            role=UserRole.TENANT_VIEWER,
        )
        _run(uc.execute(dto, acting_user=admin))
        with self.assertRaises(EntityAlreadyExistsError):
            _run(uc.execute(dto, acting_user=admin))

    def test_seat_quota_enforced(self):
        h = build_harness()
        tenant, admin = self._make_tenant_and_admin(h)
        uc = CreateUserUseCase(h.user_repo, h.tenant_repo, h.audit_repo, h.password_hasher)
        seat_limit = tenant.limits.max_team_users  # STARTER = 5, admin already counts as 1

        for i in range(seat_limit - 1):
            _run(uc.execute(
                CreateUserRequestDTO(
                    acting_user_id=admin.id.value, tenant_id=tenant.id.value,
                    email=f"user{i}@apnamestri.com", full_name=f"User {i}",
                    password="Pass123!", role=UserRole.TENANT_VIEWER,
                ),
                acting_user=admin,
            ))
        with self.assertRaises(QuotaExceededError):
            _run(uc.execute(
                CreateUserRequestDTO(
                    acting_user_id=admin.id.value, tenant_id=tenant.id.value,
                    email="overflow@apnamestri.com", full_name="Overflow",
                    password="Pass123!", role=UserRole.TENANT_VIEWER,
                ),
                acting_user=admin,
            ))

    def test_cross_tenant_user_creation_blocked(self):
        h = build_harness()
        tenant_a, admin_a = self._make_tenant_and_admin(h)
        tenant_b = Tenant.create("ChooseAgain", "choose-again", BrandingConfig("ChooseAgain", "#1a1a2e", "#e94560"))
        tenant_b.transition_to(TenantStatus.ACTIVE)
        _run(h.tenant_repo.save(tenant_b))

        uc = CreateUserUseCase(h.user_repo, h.tenant_repo, h.audit_repo, h.password_hasher)
        from src.domain.exceptions import TenantIsolationViolationError

        with self.assertRaises(TenantIsolationViolationError):
            _run(uc.execute(
                CreateUserRequestDTO(
                    acting_user_id=admin_a.id.value, tenant_id=tenant_b.id.value,
                    email="intruder@choose-again.com", full_name="Intruder",
                    password="Pass123!", role=UserRole.TENANT_VIEWER,
                ),
                acting_user=admin_a,
            ))


if __name__ == "__main__":
    unittest.main(verbosity=2)
