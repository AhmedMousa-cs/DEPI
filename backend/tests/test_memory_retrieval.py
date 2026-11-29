from __future__ import annotations

import datetime
import pytest
from sqlalchemy import inspect
from app.memory.retrieval import search_project_notes
from app.db.session import SessionLocal
from app.db.models import Decision, ExecutionEvent, Project, User
from app.db import models

def test_search_project_notes():
    with SessionLocal() as db:
        user_mapper = inspect(User)
        user_kwargs = {
            "email": "mem_test@example.com",
            "name": "Mem Tester",
            "role": "PM",
            "password_hash": "x"
        }
        for c in user_mapper.columns:
            if not c.nullable and not c.primary_key and c.default is None and c.key not in user_kwargs:
                pt = getattr(c.type, "python_type", str)
                if pt == str:
                    user_kwargs[c.key] = "test"
                elif pt in (int, float):
                    user_kwargs[c.key] = 1
                elif pt in (datetime.datetime, datetime.date, datetime.time):
                    user_kwargs[c.key] = datetime.datetime.now(datetime.timezone.utc)
                else:
                    user_kwargs[c.key] = "test"
        user = User(**user_kwargs)
        db.add(user)
        db.commit()
        db.refresh(user)

        proj_mapper = inspect(Project)
        proj_kwargs = {"name": "Memory Test Project"}
        for c in proj_mapper.columns:
            if not c.nullable and not c.primary_key and c.default is None and c.key not in proj_kwargs:
                pt = getattr(c.type, "python_type", str)
                if pt == str:
                    proj_kwargs[c.key] = "test"
                elif pt in (int, float):
                    proj_kwargs[c.key] = 1
                elif pt in (datetime.datetime, datetime.date, datetime.time):
                    proj_kwargs[c.key] = datetime.datetime.now(datetime.timezone.utc)
                else:
                    proj_kwargs[c.key] = "test"
        if "status" in proj_mapper.columns:
            proj_kwargs["status"] = "active"
        project = Project(**proj_kwargs)
        db.add(project)
        db.commit()
        db.refresh(project)
        project_id = project.id
        
        dec_mapper = inspect(Decision)
        dec_kwargs = {
            "project_id": project.id,
            "decided_by": user.id,
            "subject_type": "plan",
            "subject_id": 1,
            "decision": "approved",
            "title": "Critical blocker identified",
            "reason": "Database migration blocker."
        }
        for c in dec_mapper.columns:
            if not c.nullable and not c.primary_key and c.default is None and c.key not in dec_kwargs:
                pt = getattr(c.type, "python_type", str)
                if pt == str:
                    dec_kwargs[c.key] = "test"
                elif pt in (int, float):
                    dec_kwargs[c.key] = 1
                elif pt in (datetime.datetime, datetime.date, datetime.time):
                    dec_kwargs[c.key] = datetime.datetime.now(datetime.timezone.utc)
                else:
                    dec_kwargs[c.key] = "test"
        decision = Decision(**dec_kwargs)
        db.add(decision)
        
        evt_mapper = inspect(ExecutionEvent)
        evt_kwargs = {
            "project_id": project.id,
            "raw_text": "Potential delay in schedule risk."
        }
        for c in evt_mapper.columns:
            if not c.nullable and not c.primary_key and c.default is None and c.key not in evt_kwargs:
                pt = getattr(c.type, "python_type", str)
                if pt == str:
                    evt_kwargs[c.key] = "test"
                elif pt in (int, float):
                    evt_kwargs[c.key] = 1
                elif pt in (datetime.datetime, datetime.date, datetime.time):
                    evt_kwargs[c.key] = datetime.datetime.now(datetime.timezone.utc)
                else:
                    evt_kwargs[c.key] = "test"
        event = ExecutionEvent(**evt_kwargs)
        db.add(event)
        
        db.commit()
        
        try:
            results = search_project_notes(db, project_id, "blocker")
            assert isinstance(results, list)
            assert len(results) >= 1
            for r in results:
                assert "source" in r
                assert "title" in r
                assert "snippet" in r
                assert "created_at" in r
        finally:
            db.delete(decision)
            db.delete(event)
            db.delete(project)
            db.delete(user)
            db.commit()






