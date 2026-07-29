import asyncio, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.unit.harness import build_harness
from src.application.use_cases.matching.matching_use_cases import (
    RegisterWorkerUseCase, MatchWorkersUseCase, CreateBookingUseCase,
    UpdateWorkerAvailabilityUseCase, RegisterWorkerRequestDTO, MatchWorkersRequestDTO,
    CreateBookingRequestDTO, _compute_match_score,
)
from src.domain.entities import Tenant, TenantStatus
from src.domain.entities.service_booking import BookingStatus
from src.domain.entities.worker_profile import WorkerProfile, WorkerStatus
from src.domain.exceptions import EntityAlreadyExistsError, InvariantViolationError
from src.domain.value_objects import BrandingConfig, TenantId, WorkerCategory
from src.infrastructure.persistence.in_memory.phase2_repositories import (
    InMemoryWorkerRepository, InMemoryServiceBookingRepository,
)
from agents.apna_mestri.matching.agent_config import build_matching_agent


def _run(c): return asyncio.run(c)
def _make_tenant():
    t = Tenant.create("AM", "apna-mestri", BrandingConfig("AM", "#C0392B", "#F4D03F"))
    t.transition_to(TenantStatus.ACTIVE)
    return t

def _reg(tenant_id, name="Suresh", phone="9876543210", category="mason", rate_min=900.0):
    return RegisterWorkerRequestDTO(
        tenant_id=tenant_id, full_name=name, phone=phone, category=category,
        city="Hyderabad", locality="Gachibowli", experience_years=5,
        daily_rate_min=rate_min, daily_rate_max=rate_min+200,
    )


class TestRegisterWorkerUseCase(unittest.TestCase):
    def test_registers_worker(self):
        h = build_harness()
        t = _make_tenant()
        _run(h.tenant_repo.save(t))
        uc = RegisterWorkerUseCase(h.worker_repo)
        dto = _run(uc.execute(_reg(t.id.value)))
        self.assertEqual(dto.full_name, "Suresh")
        self.assertEqual(dto.status, "pending_verification")

    def test_prevents_duplicate_phone(self):
        h = build_harness()
        t = _make_tenant()
        uc = RegisterWorkerUseCase(h.worker_repo)
        _run(uc.execute(_reg(t.id.value)))
        with self.assertRaises(EntityAlreadyExistsError):
            _run(uc.execute(_reg(t.id.value)))

    def test_rejects_unknown_category(self):
        h = build_harness()
        t = _make_tenant()
        uc = RegisterWorkerUseCase(h.worker_repo)
        req = RegisterWorkerRequestDTO(
            tenant_id=t.id.value, full_name="X", phone="111", category="ninja",
            city="Hyd", locality="", experience_years=1, daily_rate_min=500, daily_rate_max=700,
        )
        with self.assertRaises(InvariantViolationError):
            _run(uc.execute(req))


class TestMatchWorkersUseCase(unittest.TestCase):
    def _setup_workers(self, h, tenant):
        uc = RegisterWorkerUseCase(h.worker_repo)
        workers_data = [
            ("Ravi", "9001", "mason", 950.0, 4.8, True),
            ("Suresh", "9002", "mason", 1000.0, 4.2, False),
            ("Mahesh", "9003", "mason", 850.0, 3.9, False),
        ]
        for name, phone, cat, rate, rating, verified in workers_data:
            dto = _run(uc.execute(RegisterWorkerRequestDTO(
                tenant_id=tenant.id.value, full_name=name, phone=phone, category=cat,
                city="Hyderabad", locality="Gachibowli", experience_years=4,
                daily_rate_min=rate, daily_rate_max=rate + 150,
            )))
            # Activate and set rating directly on the entity
            w = _run(h.worker_repo.get_by_id(
                __import__('src.domain.value_objects.identifiers', fromlist=['WorkerId']).WorkerId(dto.id),
                tenant.id
            ))
            w.activate()
            if verified:
                w.mark_verified()
            w.update_rating(rating)
            _run(h.worker_repo.save(w))

    def test_returns_scored_matches_in_order(self):
        h = build_harness()
        t = _make_tenant()
        _run(h.tenant_repo.save(t))
        self._setup_workers(h, t)
        uc = MatchWorkersUseCase(h.worker_repo)
        result = _run(uc.execute(MatchWorkersRequestDTO(
            tenant_id=t.id.value, category="mason", city="Hyderabad", limit=5,
        )))
        self.assertEqual(result.query_category, "mason")
        self.assertGreater(len(result.workers), 0)
        scores = [w.match_score for w in result.workers]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_filters_by_max_rate(self):
        h = build_harness()
        t = _make_tenant()
        _run(h.tenant_repo.save(t))
        self._setup_workers(h, t)
        uc = MatchWorkersUseCase(h.worker_repo)
        result = _run(uc.execute(MatchWorkersRequestDTO(
            tenant_id=t.id.value, category="mason", city="Hyderabad",
            max_daily_rate=900.0, limit=5,
        )))
        for w in result.workers:
            self.assertLessEqual(w.daily_rate_min, 900.0)

    def test_returns_no_results_for_unavailable_city(self):
        h = build_harness()
        t = _make_tenant()
        uc = MatchWorkersUseCase(h.worker_repo)
        result = _run(uc.execute(MatchWorkersRequestDTO(
            tenant_id=t.id.value, category="mason", city="Mumbai",
        )))
        self.assertEqual(result.total_found, 0)
        self.assertIn("No", result.recommendation_notes)


class TestCreateBookingUseCase(unittest.TestCase):
    def test_creates_booking_and_marks_worker_busy(self):
        h = build_harness()
        t = _make_tenant()
        _run(h.tenant_repo.save(t))
        reg_uc = RegisterWorkerUseCase(h.worker_repo)
        worker_dto = _run(reg_uc.execute(_reg(t.id.value, name="Ram", phone="8888888888")))
        from src.domain.value_objects.identifiers import WorkerId
        w = _run(h.worker_repo.get_by_id(WorkerId(worker_dto.id), t.id))
        w.activate()
        _run(h.worker_repo.save(w))

        uc = CreateBookingUseCase(h.booking_repo, h.worker_repo)
        booking = _run(uc.execute(CreateBookingRequestDTO(
            tenant_id=t.id.value, worker_id=worker_dto.id, category="mason",
            customer_name="Customer A", customer_phone="7777777777",
            project_description="Brickwork for 2BHK", location="Plot 5, Gachibowli",
            city="Hyderabad", start_date="2025-08-01T08:00:00",
            estimated_days=10, agreed_daily_rate=950.0,
        )))
        self.assertEqual(booking.status, "worker_assigned")
        self.assertEqual(booking.estimated_total, 9500.0)

        updated_worker = _run(h.worker_repo.get_by_id(WorkerId(worker_dto.id), t.id))
        self.assertEqual(updated_worker.availability.value, "busy")

    def test_rejects_unavailable_worker(self):
        h = build_harness()
        t = _make_tenant()
        reg_uc = RegisterWorkerUseCase(h.worker_repo)
        w_dto = _run(reg_uc.execute(_reg(t.id.value)))
        # Worker is pending_verification, not active => not available
        uc = CreateBookingUseCase(h.booking_repo, h.worker_repo)
        with self.assertRaises(InvariantViolationError):
            _run(uc.execute(CreateBookingRequestDTO(
                tenant_id=t.id.value, worker_id=w_dto.id, category="mason",
                customer_name="X", customer_phone="000", project_description="X",
                location="X", city="Hyderabad", start_date="2025-08-01T08:00:00",
                estimated_days=1, agreed_daily_rate=900.0,
            )))


class TestMatchingAgentConfig(unittest.TestCase):
    def test_builds_correctly(self):
        agent = build_matching_agent(TenantId.generate())
        self.assertEqual(agent.slug, "apna-mestri-matching")
        from src.domain.value_objects import KnowledgeDomain
        self.assertIn(KnowledgeDomain.LABOUR_MATCHING, agent.system_prompt_config.knowledge_domains)


if __name__ == "__main__":
    unittest.main(verbosity=2)
