# Chat and Retrieval Routes
#
# Accepts questions from authenticated users, rewrites follow-ups into
# standalone questions using recent chat history, retrieves matching chunks
# for that user only, and generates a grounded answer with sources.
#=============================================================================

import json

from fastapi import APIRouter, Depends

from models.user import User
from utils.auth import get_current_user
from services.agent import run_agent

router = APIRouter(
    prefix="/chat",
    tags=["Chat"]
)


@router.get("/search")
def search(
    query: str,
    history: str = "[]",
    current_user: User = Depends(get_current_user)
):
    try:
        history_list = json.loads(history)[-6:]
    except Exception:
        history_list = []

    return run_agent(query=query, history=history_list, user_id=current_user.id)