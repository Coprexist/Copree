"""私信活动状态的代次语义：旧事件收尾不能清掉新消息或新一轮的状态。"""
from __future__ import annotations

from app.ai import activity_state


def test_clear_with_generation_keeps_newer_entry():
    key = "dm:test-generation"
    try:
        activity_state.begin(key, 1, name="A", generation="queue:1")
        activity_state.begin(key, 1, name="A", generation="turn:2")
        assert activity_state.clear(key, 1, generation="queue:1") is False
        assert activity_state.get(key)[1]["name"] == "A"
        assert activity_state.clear(key, 1, generation="turn:2") is True
        assert activity_state.get(key) == {}
        assert activity_state.clear(key, 1, generation="turn:2") is False
    finally:
        activity_state.clear(key, 1)


def test_mark_keeps_generation():
    key = "dm:test-generation-mark"
    try:
        activity_state.begin(key, 2, name="B", generation="turn:9")
        activity_state.mark(key, 2, activity_state.STATE_TYPING)
        entry = activity_state.entry_of(key, 2)
        assert entry is not None and entry["generation"] == "turn:9"
        assert entry["state"] == activity_state.STATE_TYPING
    finally:
        activity_state.clear(key, 2)
