from helpers import assign_tl, client, make_project, pm_headers, tl_headers


def test_spike_start_and_resume_are_retired():
    pm = pm_headers()
    project_id = make_project(pm)["id"]
    start = client.post(f"/projects/{project_id}/graph/start", json={"input_text": "legacy"}, headers=pm)
    resume = client.post(f"/projects/{project_id}/graph/resume",
                         json={"decision": "approved"}, headers=pm)
    for response in (start, resume):
        assert response.status_code == 410
        assert response.json()["detail"]["code"] == "spike_graph_retired"


def test_spike_status_is_read_only_and_keeps_project_access_rules():
    pm = pm_headers()
    tl = tl_headers()
    project_id = make_project(pm)["id"]
    status = client.get(f"/projects/{project_id}/graph/status", headers=pm)
    assert status.status_code == 200 and status.json()["state"] == "retired"
    assert client.get(f"/projects/{project_id}/graph/status", headers=tl).status_code == 403
    assign_tl(project_id)
    assert client.get(f"/projects/{project_id}/graph/status", headers=tl).status_code == 200


def test_spike_endpoints_keep_auth_and_project_validation():
    assert client.post("/projects/99999/graph/start", json={"input_text": "legacy"}).status_code == 401
    assert client.post("/projects/99999/graph/start", json={"input_text": "legacy"},
                       headers=pm_headers()).status_code == 404
