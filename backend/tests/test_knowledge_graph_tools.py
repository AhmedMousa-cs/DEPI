"""Phase 4: the graph tools Agent 4 may call. Read-only, project-scoped, no ids in arguments."""
from __future__ import annotations

import json

from app.agents.agent4_testing import InMemoryPlanStore, sample_snapshot
from app.tools.plan_tools import READ_TOOL_NAMES, build_plan_tools


def _tools():
    return {t.name: t for t in build_plan_tools(InMemoryPlanStore(sample_snapshot()))}


def _run_tool(name, args, *, store=None, project_id=1, version=1):
    from langchain.agents import create_agent
    from langchain_core.messages import HumanMessage

    from app.agents.agent4_testing import ScriptedChatModel, final_msg, tool_msg
    from app.tools.plan_tools import Agent4Context

    store = store or InMemoryPlanStore(sample_snapshot())
    model = ScriptedChatModel(script=[tool_msg((name, args)), final_msg()])
    agent = create_agent(model, tools=build_plan_tools(store), context_schema=Agent4Context)
    result = agent.invoke({"messages": [HumanMessage("go")]},
                          context=Agent4Context(project_id=project_id, plan_version_id=version))
    content = next(m for m in result["messages"] if m.type == "tool").content
    try:
        return json.loads(content)
    except ValueError:
        return {"error": content}


def _relationship_payload(status="candidate"):
    return {
        "node": {"id": 7, "project_id": 1, "node_type": "task", "entity_table": "tasks",
                 "entity_id": 11, "label": "Design booking flow", "canonical_key": "tasks:11",
                 "metadata": {}},
        "edges_out": [{"id": 3, "project_id": 1, "source_node_id": 7, "target_node_id": 8,
                       "relation_type": "DEPENDS_ON", "verification_status": status,
                       "confidence": 0.6, "reason": "task_dependencies row",
                       "extraction_method": "deterministic", "evidence_source_id": None,
                       "evidence_text": None}],
        "edges_in": [],
        "neighbors": [{"id": 8, "project_id": 1, "node_type": "task", "entity_table": "tasks",
                       "entity_id": 12, "label": "Build booking API",
                       "canonical_key": "tasks:12", "metadata": {}}],
    }


def _context_payload(status="candidate"):
    return {
        "entities": [{"id": 7, "project_id": 1, "node_type": "task", "entity_table": "tasks",
                      "entity_id": 11, "label": "Design booking flow",
                      "canonical_key": "tasks:11", "metadata": {}}],
        "relationships": [{"id": 3, "verification_status": status,
                           "relation_type": "DEPENDS_ON", "confidence": 0.6}],
        "evidence": [{"citation": "knowledge_edge:3", "snippet": "task_dependencies row"}],
        "citations": [{"citation": "knowledge_edge:3", "type": "edge", "id": 3}],
        "reasoning_path": ["[e3] Design booking flow --[DEPENDS_ON]--> Build booking API (candidate, deterministic)"],
        "confidence": "medium",
        "truncated": False,
        "terms": ["booking"],
        "error": None,
    }


def test_the_graph_tools_are_registered_read_tools_with_no_ids_in_their_schemas():
    assert {"get_entity_relationships", "retrieve_graph_context"} <= set(READ_TOOL_NAMES)
    tools = _tools()

    rel_props = set(tools["get_entity_relationships"].tool_call_schema.model_json_schema()["properties"])
    assert rel_props == {"entity_table", "entity_id"}
    q_props = set(tools["retrieve_graph_context"].tool_call_schema.model_json_schema()["properties"])
    assert q_props == {"question"}
    assert not (rel_props | q_props) & {"project_id", "plan_version_id", "run_id", "version", "runtime"}


def test_entity_relationships_use_the_runtime_project_and_expose_verification_status():
    store = InMemoryPlanStore(sample_snapshot(),
                             relationships={("tasks", 11): _relationship_payload("candidate")})
    out = _run_tool("get_entity_relationships", {"entity_table": "tasks", "entity_id": 11}, store=store)
    assert out["node"]["entity_id"] == 11
    assert out["edges_out"][0]["verification_status"] == "candidate"
    assert out["neighbors"][0]["label"] == "Build booking API"

    other = _run_tool("get_entity_relationships", {"entity_table": "tasks", "entity_id": 11},
                      store=store, project_id=999)
    assert "error" in other and "node" not in other


def test_graph_context_never_returns_another_projects_data():
    store = InMemoryPlanStore(sample_snapshot(), graph_context=_context_payload())
    out = _run_tool("retrieve_graph_context", {"question": "what blocks the booking flow?"}, store=store)
    assert out["confidence"] == "medium"
    assert out["relationships"][0]["verification_status"] == "candidate"

    other = _run_tool("retrieve_graph_context", {"question": "what blocks the booking flow?"},
                      store=store, project_id=999)
    assert other["entities"] == [] and other["relationships"] == []
    assert other["citations"] == [] and other["error"] == "project not found"


def test_an_empty_graph_returns_a_safe_fallback_instead_of_raising():
    for args in ({"question": "anything at all"}, {"question": ""}):
        out = _run_tool("retrieve_graph_context", args)
        assert out["entities"] == [] and out["reasoning_path"] == []
        assert out["confidence"] == "low" and out.get("error") in (None, "")
