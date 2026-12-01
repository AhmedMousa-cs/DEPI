"""Notifications API endpoints (authenticated and scoped to the current user)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.api.common import user_has_project_access
from app.auth.dependencies import get_current_user
from app.db.models import Notification, ProjectMember, User
from app.db.session import get_db
from app.schemas.notifications import NotificationOut

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _visible_to(user: User):
    return or_(
        Notification.user_id == user.id,
        and_(
            Notification.user_id.is_(None),
            or_(Notification.role_target.is_(None), Notification.role_target == user.role),
        ),
    )


def _project_scope(db: Session, user: User):
    if user.role == "PM":
        return None
    member_projects = select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)
    return or_(Notification.project_id.is_(None), Notification.project_id.in_(member_projects))


@router.get("", response_model=list[NotificationOut])
def list_notifications(
    project_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(Notification).where(_visible_to(user))
    if project_id is not None:
        if not user_has_project_access(db, user, project_id):
            raise HTTPException(403, "Access to project denied")
        stmt = stmt.where(Notification.project_id == project_id)
    scope = _project_scope(db, user)
    if scope is not None:
        stmt = stmt.where(scope)
    return list(db.scalars(stmt.order_by(Notification.id.desc()).limit(50)))


@router.post("/{notif_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notif_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    notif = db.get(Notification, notif_id)
    if notif is None:
        raise HTTPException(404, "Notification not found")
    if notif.project_id is not None and not user_has_project_access(db, user, notif.project_id):
        raise HTTPException(404, "Notification not found")
    if notif.user_id is not None and notif.user_id != user.id:
        raise HTTPException(404, "Notification not found")
    notif.is_read = True
    db.commit()
    db.refresh(notif)
    return notif
