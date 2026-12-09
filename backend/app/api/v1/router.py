from fastapi import APIRouter

from app.api.v1.endpoints import (
    answer_proposals,
    assessments,
    auth,
    contradictions,
    cynomi_export,
    evidence,
    evidence_items,
    expert_reviews,
    gaps,
    health,
    interviews,
    organizations,
    passage_matches,
    reference_data,
    reports,
    tenant_snapshots,
    report_verification,
    traces,
)


api_router = APIRouter()

api_router.include_router(auth.router)
api_router.include_router(health.router)
api_router.include_router(reference_data.router)
api_router.include_router(organizations.router)
api_router.include_router(assessments.router)
api_router.include_router(interviews.router)
api_router.include_router(traces.router)
api_router.include_router(
    evidence.router,
    prefix="/evidence",
    tags=["evidence"],
)
api_router.include_router(expert_reviews.router)
api_router.include_router(reports.router)
api_router.include_router(report_verification.router)
api_router.include_router(gaps.router)
api_router.include_router(passage_matches.router)
api_router.include_router(answer_proposals.router)
api_router.include_router(tenant_snapshots.router)
api_router.include_router(evidence_items.router)
api_router.include_router(contradictions.router)
api_router.include_router(cynomi_export.router)
