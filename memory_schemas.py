from __future__ import annotations
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, EmailStr
from src.application.use_cases.vendor.vendor_use_cases import (
    RegisterVendorUseCase, SubmitDocumentUseCase, SubmitForReviewUseCase,
    ApproveVendorUseCase, ListVendorsUseCase, RegisterVendorRequestDTO, SubmitDocumentRequestDTO,
)
from src.domain.entities import User
from src.presentation.api.v1.dependencies.container import get_llm_provider_factory
from src.presentation.api.v1.dependencies.db_session import get_repositories
from src.presentation.api.v1.dependencies.tenant_scope import require_tenant_scoped_user
from src.infrastructure.persistence.in_memory.phase2_repositories import InMemoryVendorRepository

router = APIRouter(prefix="/vendors", tags=["Agent 3 — Vendor Onboarding AI"])
_vendor_store = InMemoryVendorRepository()


class RegisterVendorRequest(BaseModel):
    business_name: str = Field(..., min_length=2)
    contact_name: str = Field(..., min_length=2)
    phone: str = Field(..., min_length=10)
    email: EmailStr
    city: str = Field(..., min_length=2)
    business_description: str = Field(..., min_length=10,
        description="Describe what your business sells or provides")
    agent_slug: str = Field(default="apna-mestri-vendor-onboarding")


class SubmitDocRequest(BaseModel):
    doc_type: str = Field(..., description="gst_certificate | pan_card | business_registration | bank_details")
    reference: str = Field(..., description="URL or storage reference to the uploaded document")


@router.post("", status_code=201, summary="Register a new vendor (AI auto-classifies category)")
async def register_vendor(
    payload: RegisterVendorRequest,
    current_user: User = Depends(require_tenant_scoped_user),
    repos=Depends(get_repositories),
):
    uc = RegisterVendorUseCase(_vendor_store, repos.agent_repo, get_llm_provider_factory())
    return await uc.execute(RegisterVendorRequestDTO(
        tenant_id=current_user.tenant_id.value,
        business_name=payload.business_name, contact_name=payload.contact_name,
        phone=payload.phone, email=payload.email, city=payload.city,
        business_description=payload.business_description, agent_slug=payload.agent_slug,
    ))


@router.post("/{vendor_id}/documents", summary="Submit a document for a vendor")
async def submit_document(
    vendor_id: str, payload: SubmitDocRequest,
    current_user: User = Depends(require_tenant_scoped_user),
):
    uc = SubmitDocumentUseCase(_vendor_store)
    return await uc.execute(SubmitDocumentRequestDTO(
        tenant_id=current_user.tenant_id.value,
        vendor_id=vendor_id, doc_type=payload.doc_type, reference=payload.reference,
    ))


@router.post("/{vendor_id}/submit-for-review", summary="Submit vendor for human review")
async def submit_for_review(
    vendor_id: str, current_user: User = Depends(require_tenant_scoped_user),
):
    uc = SubmitForReviewUseCase(_vendor_store)
    return await uc.execute(current_user.tenant_id.value, vendor_id)


@router.post("/{vendor_id}/approve", summary="Approve and activate a vendor (admin only)")
async def approve_vendor(
    vendor_id: str, current_user: User = Depends(require_tenant_scoped_user),
):
    uc = ApproveVendorUseCase(_vendor_store)
    return await uc.execute(current_user.tenant_id.value, vendor_id)


@router.get("", summary="List vendors with optional filters")
async def list_vendors(
    status: str | None = Query(default=None),
    category: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_tenant_scoped_user),
):
    uc = ListVendorsUseCase(_vendor_store)
    return await uc.execute(current_user.tenant_id.value, status=status, category=category, limit=limit, offset=offset)
