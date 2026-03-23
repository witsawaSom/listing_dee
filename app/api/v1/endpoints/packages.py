import logging
from fastapi import APIRouter, HTTPException
from app.schemas.packages import BuyPackageRequest, BuyPackageResponse
from app.services import store

router = APIRouter()
logger = logging.getLogger(__name__)

@router.post(
    "/buy-package",
    response_model=BuyPackageResponse,
    summary="Buy a credit package for a user",
)
async def buy_package(payload: BuyPackageRequest):
    try:
        # Fetch package details
        package = await store.get_package(payload.package_id)
        if not package:
            raise HTTPException(status_code=404, detail="Package not found")
        
        if not package.get("is_active", True):
            raise HTTPException(status_code=400, detail="Package is no longer active")

        # Create transaction and add credits via store
        result = await store.create_transaction(
            user_id=payload.user_id,
            package_id=payload.package_id,
            amount_baht=payload.amount_baht,
            credits_received=package.get("credits_received", 0),
            slip_url=payload.slip_url
        )

        return BuyPackageResponse(
            transaction_id=result["transaction_id"],
            status=result["status"],
            credits_added=result["credits_added"],
            new_balance=result["new_balance"]
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("Error processing buy-package: %s", exc)
        raise HTTPException(status_code=500, detail="Internal server error")
