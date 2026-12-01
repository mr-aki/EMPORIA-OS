from emporia_api.auth import create_access_token, hash_password
from emporia_api.database import SessionLocal
from emporia_api.models import User, WorkspaceMembership


def _admin_headers(workspace_id: str) -> dict[str, str]:
    with SessionLocal() as session:
        user = User(
            email="cancellation-reviewer@example.com",
            display_name="Cancellation Reviewer",
            password_hash=hash_password("AnotherStrongPassword!2026"),
        )
        session.add(user)
        session.flush()
        session.add(
            WorkspaceMembership(
                workspace_id=workspace_id,
                user_id=user.id,
                role="admin",
            )
        )
        session.commit()
        user_id = user.id
    token = create_access_token(user_id, workspace_id)
    return {"Authorization": f"Bearer {token}"}


def test_cancelling_approved_action_preserves_approval_note_and_audits_reason(
    client, auth_headers
):
    payload = {
        "action_type": "inventory.stock.adjust",
        "target_ref": "SKU-CANCEL-001",
        "summary": "Correct the stock count after supplier withdrawal",
        "inputs": {
            "sku": "SKU-CANCEL-001",
            "location_id": "warehouse-main",
            "quantity_delta": -2,
            "reason": "Supplier withdrawal correction",
        },
    }
    created = client.post(
        "/api/v1/actions/requests",
        json=payload,
        headers=auth_headers,
    )
    assert created.status_code == 201, created.text
    request_id = created.json()["id"]
    workspace_id = client.get("/api/v1/auth/me", headers=auth_headers).json()[
        "workspaces"
    ][0]["id"]
    reviewer_headers = _admin_headers(workspace_id)

    approval_note = "Approved against the signed cycle-count evidence"
    approved = client.post(
        f"/api/v1/actions/requests/{request_id}/approve",
        json={"note": approval_note},
        headers=reviewer_headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["decision_note"] == approval_note

    cancellation_reason = "Supplier withdrew the order before stock adjustment"
    cancelled = client.post(
        f"/api/v1/actions/requests/{request_id}/cancel",
        json={"note": cancellation_reason},
        headers=auth_headers,
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["decision_note"] == approval_note

    events = client.get("/api/v1/audit-events", headers=auth_headers)
    assert events.status_code == 200, events.text
    cancellation_event = next(
        event
        for event in events.json()
        if event["action"] == "business_action.cancelled"
        and event["resource_id"] == request_id
    )
    assert cancellation_event["detail"] == f"cancellation_reason:{cancellation_reason}"
