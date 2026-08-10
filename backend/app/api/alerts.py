from fastapi import APIRouter
from app.services.alert_service import get_intraday_alerts
from app.schemas.alerts import Alert, AlertResponse

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=AlertResponse)
async def alerts():
    raw = get_intraday_alerts()
    alert_list = []
    for item in raw:
        try:
            alert_list.append(Alert(**{k: v for k, v in item.items() if k in Alert.model_fields}))
        except Exception:
            pass
    critical = sum(1 for a in alert_list if a.severity == "CRITICAL")
    warning = sum(1 for a in alert_list if a.severity == "WARNING")
    return AlertResponse(alerts=alert_list, count=len(alert_list), critical_count=critical, warning_count=warning)
