from __future__ import annotations

from typing import Any, List, Dict
from sqlalchemy import or_, inspect
from app.db.models import Decision, ExecutionEvent
from app.db import models

def search_project_notes(db: Any, project_id: int, query: str, limit: int = 5) -> List[Dict[str, Any]]:
    """
    Search project notes, decisions, and execution events for a given project and query string.
    Returns a list of dicts with keys: source, title, snippet, created_at.
    """
    results: List[Dict[str, Any]] = []
    
    terms = [t.strip() for t in query.split() if t.strip()]
    if not terms:
        terms = [query]

    candidate_models = []
    for model_name in ["ProjectNote", "Decision", "ExecutionEvent"]:
        model_cls = getattr(models, model_name, None)
        if model_cls is not None:
            candidate_models.append((model_name, model_cls))

    for source_name, model_cls in candidate_models:
        try:
            mapper = inspect(model_cls)
            columns = {c.key for c in mapper.columns}
            
            if "project_id" not in columns:
                continue
                
            stmt = db.query(model_cls).filter(model_cls.project_id == project_id)
            
            text_cols = [
                c.key for c in mapper.columns 
                if hasattr(c.type, "python_type") and c.type.python_type == str
            ]
            
            if text_cols and terms:
                or_filters = []
                for term in terms:
                    pattern = f"%{term}%"
                    for col_name in text_cols:
                        col_attr = getattr(model_cls, col_name)
                        or_filters.append(col_attr.ilike(pattern))
                if or_filters:
                    stmt = stmt.filter(or_(*or_filters))
            
            order_col = None
            for col_name in ["created_at", "timestamp", "updated_at", "id"]:
                if col_name in columns:
                    order_col = getattr(model_cls, col_name)
                    break
            if order_col is not None:
                stmt = stmt.order_by(order_col.desc())
                
            items = stmt.limit(limit).all()
            
            for item in items:
                title = None
                for t_col in ["title", "name", "event_type", "summary", "subject"]:
                    if t_col in columns and getattr(item, t_col):
                        title = str(getattr(item, t_col))
                        break
                if not title:
                    title = f"{source_name} #{getattr(item, 'id', 'unknown')}"
                
                snippet = None
                for s_col in ["content", "body", "description", "details", "payload", "note", "text", "reason"]:
                    if s_col in columns and getattr(item, s_col):
                        val = str(getattr(item, s_col))
                        snippet = val[:200] + "..." if len(val) > 200 else val
                        break
                if not snippet:
                    parts = []
                    for c_key in columns:
                        if c_key not in ("id", "project_id", "created_at", "updated_at") and getattr(item, c_key):
                            parts.append(f"{c_key}: {getattr(item, c_key)}")
                    snippet = ", ".join(parts)[:200] if parts else f"{source_name} record"
                
                created_at = None
                for dt_col in ["created_at", "timestamp", "updated_at"]:
                    if dt_col in columns and getattr(item, dt_col):
                        created_at = getattr(item, dt_col)
                        break
                
                results.append({
                    "source": source_name,
                    "title": title,
                    "snippet": snippet,
                    "created_at": created_at
                })
        except Exception:
            pass

    def sort_key(x):
        val = x.get("created_at")
        return val if val is not None else ""
        
    try:
        results.sort(key=sort_key, reverse=True)
    except Exception:
        pass

    return results[:limit]
