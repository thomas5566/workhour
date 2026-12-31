from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.api.dependencies import DatabaseSession, PageLimit, PageOffset
from app.auth import MonitoringUser
from app.core.config import settings
from app.repository.alert_log_crud import get_alert_logs
from app.schemas.alert_logs import AlertLog, AlertLogPage
from app.schemas.monitoring import MonitoringSummary, Pos303HistoryRow
from app.services.monitoring import (
    POS303_ERRORS,
    TAIPEI,
    build_monitoring_summary,
    get_pos303_history,
)

router = APIRouter(prefix="/monitoring", tags=["Monitoring"])


@router.get("/summary", response_model=MonitoringSummary)
def get_monitoring_summary(_: MonitoringUser) -> MonitoringSummary:
    """Return a sanitized, read-only infrastructure health snapshot."""
    return build_monitoring_summary(settings)


@router.get("/pos303/history", response_model=list[Pos303HistoryRow])
def list_pos303_history(_: MonitoringUser, day: date | None = None) -> list[Pos303HistoryRow]:
    """依台灣日期讀取 POS303 取樣紀錄，僅限已授權的監控使用者。"""
    today = datetime.now(TAIPEI).date()
    if day and (day.year < 1970 or day > today):
        raise HTTPException(status_code=422, detail="請選擇有效的歷史日期。")
    try:
        return get_pos303_history(settings, day or today)
    except POS303_ERRORS:
        raise HTTPException(status_code=503, detail="目前無法取得 POS303 歷史紀錄。") from None


@router.get("/alert-logs", response_model=AlertLogPage)
def list_alert_logs(
    _: MonitoringUser,
    db: DatabaseSession,
    date_from: Annotated[datetime | None, Query(alias="from")] = None,
    date_to: Annotated[datetime | None, Query(alias="to")] = None,
    message: Annotated[str | None, Query(max_length=500)] = None,
    offset: PageOffset = 0,
    limit: PageLimit = 100,
) -> AlertLogPage:
    """Search durable High-or-higher and approved Warning event history."""
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Start time must not be later than end time",
        )
    records, total = get_alert_logs(
        db,
        date_from=date_from,
        date_to=date_to,
        message=message,
        offset=offset,
        limit=limit,
    )
    return AlertLogPage(
        items=[AlertLog.model_validate(record) for record in records],
        total=total,
        limit=limit,
        offset=offset,
    )
