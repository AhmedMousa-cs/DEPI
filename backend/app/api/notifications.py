"""Notifications API endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Notification
from app.db.session import get_db
from app.schemas.notifications import NotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
def list_notifications(
    project_id: int | None = None,
    db: Session = Depends(get_db),
):
    stmt = select(Notification).order_by(Notification.id.desc()).limit(30)
    if project_id is not None:
        stmt = stmt.where(Notification.project_id == project_id)
    return list(db.scalars(stmt))


@router.post("/{notif_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notif_id: int,
    db: Session = Depends(get_db),
):
    notif = db.get(Notification, notif_id)
    if notif is None:
        raise HTTPException(404, "Notification not found")
    notif.is_read = True
    db.commit()
    db.refresh(notif)
    return notif
