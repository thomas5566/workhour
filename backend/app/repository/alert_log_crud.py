from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import MonitoringAlertLog
from ..schemas.alert_logs import DOWNGRADED_LABEL
from ..schemas.monitoring import MonitoringProblem
from .transaction import commit_or_rollback

HIGH_SEVERITY = 4


def pending_zabbix_events(db: Session, problems: list[MonitoringProblem]) -> list[str]:
    """找出本次未達收錄條件、仍需向 Zabbix 確認狀態的事件。"""
    current = {p.event_id for p in problems if p.source == "zabbix"}
    pending = db.scalars(
        select(MonitoringAlertLog.event_id).where(
            MonitoringAlertLog.source == "zabbix",
            MonitoringAlertLog.resolved_at.is_(None),
        ).distinct()
    )
    return [event_id for event_id in pending if event_id not in current]


def synchronize_alert_logs(
    db: Session,
    problems: list[MonitoringProblem],
    observed_at: datetime,
    *,
    event_states: dict[str, tuple[int, datetime | None]] | None = None,
) -> int:
    """Record new incidents, refresh active ones, and close recovered incidents."""
    qualifying = {
        f"{problem.source}:{problem.event_id}": problem
        for problem in problems
        if problem.severity >= HIGH_SEVERITY or problem.record_history
    }
    # 本頁規則會重用識別碼。Zabbix 事件 ID 則唯一對應一次事件。
    zabbix_keys = [key for key, p in qualifying.items() if p.source == "zabbix"]
    records = db.scalars(
        select(MonitoringAlertLog).where(or_(
            MonitoringAlertLog.resolved_at.is_(None),
            MonitoringAlertLog.event_key.in_(zabbix_keys),
        )).order_by(MonitoringAlertLog.id)
    )
    by_key = {}
    for record in records:
        problem = qualifying.get(record.event_key)
        if problem:
            by_key.setdefault(record.event_key, record)
            continue
        if record.resolved_at is not None:
            continue
        if record.source == "zabbix":
            state = (event_states or {}).get(record.event_id)
            if state is None:
                continue
            severity, recovered_at = state
            if severity < HIGH_SEVERITY and (
                record.severity >= HIGH_SEVERITY or record.severity_label == DOWNGRADED_LABEL
            ):
                record.severity = severity
                record.severity_label = DOWNGRADED_LABEL
            if recovered_at is not None:
                record.resolved_at = recovered_at
        else:
            record.resolved_at = observed_at
        record.last_observed_at = observed_at

    created = 0
    for event_key, problem in qualifying.items():
        record = by_key.get(event_key)
        if record is None:
            db.add(
                MonitoringAlertLog(
                    event_key=event_key,
                    event_id=problem.event_id,
                    host_name=problem.host_name,
                    severity=problem.severity,
                    severity_label=problem.severity_label,
                    occurred_at=problem.occurred_at,
                    last_observed_at=observed_at,
                    acknowledged=problem.acknowledged,
                    source=problem.source,
                    message=problem.message,
                )
            )
            created += 1
            continue
        record.host_name = problem.host_name
        record.resolved_at = None
        record.severity = problem.severity
        record.severity_label = problem.severity_label
        record.last_observed_at = observed_at
        record.acknowledged = problem.acknowledged
        record.message = problem.message

    commit_or_rollback(db)
    return created


def get_alert_logs(
    db: Session,
    *,
    date_from: datetime | None,
    date_to: datetime | None,
    message: str | None,
    offset: int,
    limit: int,
) -> tuple[list[MonitoringAlertLog], int]:
    # 舊版可能將同一筆 Zabbix 事件重複建檔，查詢及分頁均以第一筆為準。
    originals = (
        select(func.min(MonitoringAlertLog.id))
        .where(MonitoringAlertLog.source == "zabbix")
        .group_by(MonitoringAlertLog.event_key)
    )
    filters = [or_(
        MonitoringAlertLog.source != "zabbix",
        MonitoringAlertLog.id.in_(originals),
    )]
    if date_from is not None:
        filters.append(MonitoringAlertLog.occurred_at >= date_from)
    if date_to is not None:
        filters.append(MonitoringAlertLog.occurred_at <= date_to)
    if message:
        escaped = message.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        filters.append(MonitoringAlertLog.message.ilike(f"%{escaped}%", escape="\\"))

    total = db.scalar(
        select(func.count()).select_from(MonitoringAlertLog).where(*filters)
    ) or 0
    records = list(
        db.scalars(
            select(MonitoringAlertLog)
            .where(*filters)
            .order_by(MonitoringAlertLog.occurred_at.desc(), MonitoringAlertLog.id.desc())
            .offset(offset)
            .limit(limit)
        )
    )
    return records, total
