from datetime import datetime
from pydantic import BaseModel, ConfigDict


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int | None = None
    role_target: str | None = None
    project_id: int | None = None
    kind: str
    title: str
    body: str
    link_tab: str | None = None
    is_read: bool
    created_at: datetime
