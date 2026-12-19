"""create_knowledge_note (task 1242): card in 50-knowledge pointing to the full material."""
from unittest.mock import AsyncMock, patch

import pytest

from services.memory_mcp.tools import _REQUEST_AUTH, KNOWLEDGE_MAX_LINES, register_tools
from services.recall_mcp.search import _build_scope_filter
from services.shared.auth import AgentContext
from tests.test_memory_mcp import FakePool, ToolRecorder

CTX = {"headers": {"authorization": "Bearer token"}}


def _setup(vault, write_scopes=("50-knowledge",)):
    pool = FakePool()
    recorder = ToolRecorder()

    async def pool_fn():
        return pool

    register_tools(recorder, str(vault), pool_fn, tool_set="all")
    agent_ctx = AgentContext(agent="coder", write_scopes=list(write_scopes), read_scopes=["*"])
    return recorder, agent_ctx


async def _call(recorder, agent_ctx, **kw):
    with patch("services.memory_mcp.tools.authenticate", new=AsyncMock(return_value=agent_ctx)), \
         patch("services.memory_mcp.tools._upsert_document", new=AsyncMock(return_value=(7, True))) as up, \
         patch("services.memory_mcp.tools._queue_embedding", new=AsyncMock()), \
         patch("services.memory_mcp.tools.log_audit", new=AsyncMock()):
        token = _REQUEST_AUTH.set("Bearer token")
        try:
            result = await recorder.tools["create_knowledge_note"](ctx=CTX, **kw)
        finally:
            _REQUEST_AUTH.reset(token)
    return result, up


@pytest.mark.asyncio
async def test_card_written_with_source(tmp_path) -> None:
    recorder, agent_ctx = _setup(tmp_path)
    result, up = await _call(recorder, agent_ctx, title="Reels hooks study",
                             body="Short summary.", source_path="/srv/research/hooks.md",
                             tags=["reels"])
    assert result == "created: 50-knowledge/reels-hooks-study.md"
    text = (tmp_path / "50-knowledge" / "reels-hooks-study.md").read_text(encoding="utf-8")
    assert "type: knowledge" in text and "source_path: /srv/research/hooks.md" in text
    assert text.rstrip().endswith("/srv/research/hooks.md")
    assert up.await_args.args[5] == "knowledge"


@pytest.mark.asyncio
async def test_card_requires_source(tmp_path) -> None:
    recorder, agent_ctx = _setup(tmp_path)
    with pytest.raises(ValueError, match="source_path is required"):
        await _call(recorder, agent_ctx, title="x", body="y", source_path="  ", tags=[])


@pytest.mark.asyncio
async def test_card_too_long(tmp_path) -> None:
    recorder, agent_ctx = _setup(tmp_path)
    body = "\n".join(f"line {i}" for i in range(KNOWLEDGE_MAX_LINES + 1))
    with pytest.raises(ValueError, match="max"):
        await _call(recorder, agent_ctx, title="x", body=body, source_path="/a", tags=[])


@pytest.mark.asyncio
async def test_card_needs_scope(tmp_path) -> None:
    recorder, agent_ctx = _setup(tmp_path, write_scopes=("30-decisions",))
    with pytest.raises(PermissionError, match="50-knowledge"):
        await _call(recorder, agent_ctx, title="x", body="y", source_path="/a", tags=[])


def test_recall_hides_superseded() -> None:
    sql, params = _build_scope_filter(["*"], None, None, param_offset=2)
    assert "is_latest" in sql and "IS DISTINCT FROM 'false'" in sql
    assert params == []
    sql2, params2 = _build_scope_filter(["30-decisions"], "coder", None, param_offset=2)
    assert "is_latest" in sql2 and "$2" in sql2 and "$3" in sql2
    assert params2 == [["30-decisions"], "coder"]
