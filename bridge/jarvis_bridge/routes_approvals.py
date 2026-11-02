"""The approve/reject endpoints the UI's pending-suggestion indicator hits,
and the only entry point into shared/actions.py's side-effecting code.
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from shared import actions, state_store
from bridge.jarvis_bridge import ws

router = APIRouter(prefix="/api/approvals")


@router.get("")
def list_pending():
    return [a.model_dump() for a in state_store.list_pending_approvals()]


@router.post("/{approval_id}/approve")
async def approve(approval_id: str):
    approval = state_store.get_approval(approval_id)
    if approval is None:
        raise HTTPException(404, f"no approval with id {approval_id}")
    try:
        result = actions.execute_approval(approval)
    except actions.ActionError as e:
        raise HTTPException(409, str(e)) from e
    await ws.broadcast_full_snapshot()
    return {"status": "approved", "result": result}


@router.post("/{approval_id}/reject")
async def reject(approval_id: str):
    approval = state_store.get_approval(approval_id)
    if approval is None:
        raise HTTPException(404, f"no approval with id {approval_id}")
    try:
        actions.reject_approval(approval)
    except actions.ActionError as e:
        raise HTTPException(409, str(e)) from e
    await ws.broadcast_full_snapshot()
    return {"status": "rejected"}
