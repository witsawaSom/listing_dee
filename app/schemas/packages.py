from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class BuyPackageRequest(BaseModel):
    user_id: str
    package_id: int
    amount_baht: float
    slip_url: Optional[str] = None

class BuyPackageResponse(BaseModel):
    transaction_id: str
    status: str
    credits_added: int
    new_balance: int
