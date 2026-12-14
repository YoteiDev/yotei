from fastapi import APIRouter, Depends

from ...core.deps import get_instance_id
from ...core.plugins import Plugin
from . import service

router = APIRouter(prefix="/v1/fx", tags=["fx"])


@router.get("/rates")
async def rates(base: str = "EUR", instance_id: str = Depends(get_instance_id)):
    return await service.get_rates(base.upper(), instance_id)


@router.get("/convert")
async def convert(
    amount: int, from_currency: str, to: str, instance_id: str = Depends(get_instance_id)
):
    result = await service.convert(amount, from_currency.upper(), to.upper(), instance_id)
    if result is None:
        from fastapi import HTTPException, status

        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No rate available")
    return {"amount": amount, "from": from_currency.upper(), "to": to.upper(), "result": result}


@router.post("/refresh")
async def refresh(instance_id: str = Depends(get_instance_id)):
    return await service.refresh_rates(instance_id, "EUR")


async def fx_rate(from_currency: str, to_currency: str, instance_id: str = "default") -> float | None:
    if from_currency == to_currency:
        return 1.0
    return await service.rate(from_currency, to_currency, instance_id)


plugin = Plugin(
    name="fx",
    version="0.1.0",
    description="FX / currency conversion (frankfurter.app with cache, manual fallback). Hook: fx_rate(from, to)",
    router=router,
    default_settings={
        "provider": "frankfurter",
        "base_currency": "EUR",
        "cache_ttl_seconds": 3600,
        "rates": {},
    },
    hooks={"fx_rate": fx_rate},
)
