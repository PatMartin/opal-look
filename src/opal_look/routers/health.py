"""Service-info surface outside the /api/v1 contract prefix.

v0.6.0 retires the kernel health pathItems (/api/v1/health/, /live,
/ready) and the OpalHealthReport/OpalHealthProbe schemas. Two
non-contract aliases remain: `GET /` service identity and `GET /health`
liveness for local tooling and the SPA status pill.
"""

from __future__ import annotations

from fastapi import APIRouter

from ..constants import (
    API_VERSION,
    CONTRACT_VERSION,
    SERVICE_DESCRIPTION,
    SERVICE_NAME,
    SERVICE_VERSION,
)

router = APIRouter()


@router.get("/health")
def get_health_alias() -> dict:
    return {"status": "ok"}


@router.get("/")
def get_service_info() -> dict:
    return {
        "name": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "api_version": API_VERSION,
        "contract_version": CONTRACT_VERSION,
        "description": SERVICE_DESCRIPTION,
    }
