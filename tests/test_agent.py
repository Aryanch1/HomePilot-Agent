"""HomePilot engine tests. Author: Aryanmouli Cherupalli."""

import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "desktop"))
from agent import blank_state, briefing, handle  # noqa: E402

NOW = datetime(2026, 12, 24, 9, 30, tzinfo=timezone.utc)


def run(state, command, now=NOW):
    return handle(state, command, now=now)


def test_help_lists_commands():
    result = run(blank_state(), "help")
    assert "add chore" in result["reply"]
    assert "what can i cook" in result["reply"]


def test_memory_round_trip_and_forget():
    state = blank_state()
    run(state, "remember my household members are Aryan, Sam")
    assert "Aryan, Sam" in run(state, "what do you remember")["reply"]
    run(state, "forget household members")
    assert state["preferences"] == {}


def test_add_chore_parses_room_freq_assignee():
    state = blank_state()
    result = run(state, "add chore: vacuum living room every 7 days for Aryan")
    chore = state["chores"][0]
    assert chore["title"] == "vacuum living room"
    assert chore["room"] == "living room"
    assert chore["freqDays"] == 7
    assert chore["assignee"] == "Aryan"
    assert result["verified"]


def test_add_chore_daily_in_kitchen():
    state = blank_state()
    run(state, "add chore wash dishes daily in kitchen")
    chore = state["chores"][0]
    assert chore["title"] == "wash dishes"
    assert chore["room"] == "kitchen"
    assert chore["freqDays"] == 1


def test_duplicate_chore_refused():
    state = blank_state()
    run(state, "add chore vacuum every 7 days")
    result = run(state, "add chore vacuum every 7 days")
    assert len(state["chores"]) == 1
    assert not result["verified"]


def test_done_chore_advances_due_and_streak():
    state = blank_state()
    run(state, "add chore vacuum every 7 days")
    result = run(state, "done chore vacuum")
    chore = state["chores"][0]
    assert chore["streak"] == 1
    assert chore["doneCount"] == 1
    assert "2026-12-31" in result["reply"]
    assert "chores due" not in result["reply"]
    assert "Nothing due" in run(state, "chores due")["reply"]


def test_overdue_chore_resets_streak():
    state = blank_state()
    run(state, "add chore vacuum every 7 days")
    run(state, "done chore vacuum")
    later = NOW + timedelta(days=20)
    run(state, "done chore vacuum", now=later)
    assert state["chores"][0]["streak"] == 1
    assert state["chores"][0]["doneCount"] == 2


def test_done_unknown_chore_changes_nothing():
    state = blank_state()
    result = run(state, "done chore mop")
    assert not result["verified"]
    assert state["chores"] == []


def test_rotate_chores_needs_members_then_shares_evenly():
    state = blank_state()
    run(state, "add chore vacuum every 7 days")
    run(state, "add chore mop every 7 days")
    run(state, "add chore dust every 14 days")
    assert not run(state, "rotate chores")["verified"]
    run(state, "remember my household members are Aryan, Sam")
    result = run(state, "rotate chores")
    assignees = [c["assignee"] for c in state["chores"]]
    assert assignees == ["Aryan", "Sam", "Aryan"]
    assert result["verified"]


def test_cleaning_plan_shows_week():
    state = blank_state()
    run(state, "add chore vacuum living room every 7 days")
    reply = run(state, "cleaning plan")["reply"]
    assert "Today" in reply
    assert "vacuum living room" in reply
    assert reply.count("free") >= 5


def test_shopping_add_merge_bought_clear():
    state = blank_state()
    run(state, "add to shopping list milk x2")
    run(state, "add to shopping list milk")
    run(state, "add to shopping list 3 eggs")
    assert "milk x3" in run(state, "shopping list")["reply"]
    run(state, "bought milk")
    assert "milk" not in run(state, "shopping list")["reply"]
    run(state, "clear bought items")
    assert [s["name"] for s in state["shopping"]] == ["eggs"]


def test_bought_unknown_item_refused():
    assert not run(blank_state(), "bought caviar")["verified"]


def test_pantry_add_use_low_stock():
    state = blank_state()
    run(state, "pantry add rice 5 kg low at 1")
    run(state, "use rice 4")
    assert state["pantry"][0]["qty"] == 1
    assert "rice" in run(state, "low stock")["reply"]
    result = run(state, "use rice 2")
    assert not result["verified"]
    assert state["pantry"][0]["qty"] == 1


def test_pantry_restock_and_expiry():
    state = blank_state()
    run(state, "pantry add milk 2 l low at 1 expires 2026-12-27")
    run(state, "pantry add milk 1 l")
    assert state["pantry"][0]["qty"] == 3
    assert "milk: 3 day(s) left" in run(state, "expiring soon")["reply"]
    assert "expires in 3 day(s)" in run(state, "pantry list")["reply"]


def test_what_can_i_cook_uses_pantry_only():
    state = blank_state()
    assert not run(state, "what can i cook")["verified"]
    run(state, "pantry add rice 5 kg")
    run(state, "pantry add eggs 12 items")
    run(state, "pantry add peas 1 pack")
    reply = run(state, "what can i cook")["reply"]
    assert "Egg fried rice" in reply
    assert "missing soy sauce" in reply


def test_maintenance_cycle():
    state = blank_state()
    run(state, "maintenance add replace hvac filter every 90 days")
    assert "replace hvac filter" in run(state, "maintenance list")["reply"]
    result = run(state, "done maintenance hvac filter")
    assert result["verified"]
    assert state["maintenance"][0]["lastDone"] is not None


def test_reminders_and_follow_ups():
    state = blank_state()
    run(state, "remind me to water plants tomorrow")
    assert "water plants" in run(state, "reminders")["reply"]
    run(state, "done reminder water")
    assert "No open reminders" in run(state, "reminders")["reply"]
    run(state, "track follow up landlord repair")
    assert "landlord repair" in run(state, "follow ups")["reply"]
    run(state, "resolve follow up landlord")
    assert "No open follow ups" in run(state, "follow ups")["reply"]


def test_delete_all_chores_needs_approval_and_reject_keeps():
    state = blank_state()
    run(state, "add chore vacuum every 7 days")
    result = run(state, "delete all chores")
    assert "high risk" in result["reply"]
    assert len(state["chores"]) == 1
    run(state, "reject 1")
    assert len(state["chores"]) == 1


def test_approve_clear_pantry_applies_and_verifies():
    state = blank_state()
    run(state, "pantry add rice 5 kg")
    run(state, "clear pantry")
    result = run(state, "approve 1")
    assert state["pantry"] == []
    assert "Verified: pantry is empty" in result["reply"]


def test_approval_snooze_edit_and_expiry():
    state = blank_state()
    run(state, "clear memory")
    run(state, "edit 1: Clear memory later")
    assert state["approvals"][0]["title"] == "Clear memory later"
    run(state, "snooze 1")
    assert state["approvals"][0]["snoozedUntil"] is not None
    later = NOW + timedelta(hours=100)
    result = run(state, "approvals", now=later)
    assert state["approvals"][0]["status"] == "expired"
    assert "expired" in result["reply"]


def test_briefing_covers_home():
    state = blank_state()
    run(state, "remember my household members are Aryan, Sam")
    run(state, "add chore vacuum every 7 days for Aryan")
    run(state, "pantry add milk 1 l low at 1 expires 2026-12-26")
    run(state, "add to shopping list bread")
    text = briefing(state, NOW)
    assert "Chores due now" in text
    assert "running low" in text
    assert "Expiring soon" in text
    assert "1 item(s) to buy" in text


def test_home_stats():
    state = blank_state()
    run(state, "add chore vacuum every 7 days")
    run(state, "done chore vacuum")
    reply = run(state, "home stats")["reply"]
    assert "1 completion(s)" in reply


def test_demo_mode_is_honest_without_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    result = run(blank_state(), "how do i fix a leaky faucet step by step")
    assert result["tool"] == "demo"
    assert result["mode"] == "demo"
    assert "will not invent" in result["reply"]


def test_gemini_answer_passthrough():
    result = handle(blank_state(), "any home tip", now=NOW,
                    gemini_answer="Open windows daily.", mode="live")
    assert result["tool"] == "gemini"
    assert result["mode"] == "live"
    assert result["reply"] == "Open windows daily."


def test_fake_key_falls_back_to_demo(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-test")
    result = run(blank_state(), "how do i fix a leaky faucet step by step")
    assert result["tool"] == "demo"
    assert "will not invent" in result["reply"]
