"""HomePilot Agent engine. Author: Aryanmouli Cherupalli.

A Jarvis like home helper assistant. It understands plain language
commands, plans the tool call, uses its tools and reports back, and it
verifies every change against stored state before calling anything done.

Tools: recurring chores with rooms, assignees, streaks and rotation
across household members; a cleaning plan; a shopping list; a pantry
with quantities, low stock warnings and expiry dates; meal ideas built
only from what the pantry actually holds; home maintenance schedules;
preference memory the user can view and clear; an approval inbox with
risk labels, plain consequence lines, approve, edit, reject and snooze
actions and 48 hour expiry; plain language reminders; follow up
tracking closed only when resolved; and a daily home briefing.

Gemini governs general questions when GEMINI_API_KEY is set in the
environment. With no key the agent runs in clearly labelled offline
demo mode and every local home tool still works. The key is read from
the environment only and never stored. Standard library only.
"""

import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone

APPROVAL_TTL_HOURS = 48
ROOMS = ["kitchen", "bathroom", "bedroom", "living room", "hallway",
         "office", "garage", "balcony", "laundry", "dining room", "garden"]

RECIPES = [
    ("Rice and lentil bowl", ["rice", "lentils", "onion", "garlic"]),
    ("Pasta with tomato sauce", ["pasta", "tomatoes", "garlic", "olive oil"]),
    ("Egg fried rice", ["rice", "eggs", "peas", "soy sauce"]),
    ("Oat breakfast bowl", ["oats", "milk", "banana", "honey"]),
    ("Chickpea curry", ["chickpeas", "onion", "tomatoes", "rice"]),
    ("Grilled cheese sandwich", ["bread", "cheese", "butter"]),
    ("Vegetable soup", ["potatoes", "carrots", "onion", "celery"]),
    ("Yogurt parfait", ["yogurt", "oats", "honey", "banana"]),
    ("Bean and rice burritos", ["beans", "rice", "tortillas", "cheese"]),
    ("Potato and egg skillet", ["potatoes", "eggs", "onion", "cheese"]),
]


def blank_state():
    return {
        "preferences": {},
        "chores": [],
        "shopping": [],
        "pantry": [],
        "maintenance": [],
        "reminders": [],
        "followUps": [],
        "approvals": [],
        "counters": {"chore": 0, "shopping": 0, "pantry": 0,
                     "maintenance": 0, "reminder": 0, "followUp": 0,
                     "approval": 0},
    }


def load_state(path):
    try:
        with open(path, encoding="utf-8") as handle_file:
            data = json.load(handle_file)
        state = blank_state()
        state.update(data)
        return state
    except (OSError, ValueError):
        return blank_state()


def save_state(path, state):
    with open(path, "w", encoding="utf-8") as handle_file:
        json.dump(state, handle_file, indent=2)


def _now(now=None):
    if now is None:
        return datetime.now(timezone.utc)
    if isinstance(now, str):
        return datetime.fromisoformat(now.replace("Z", "+00:00"))
    return now


def _iso(moment):
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _day(moment):
    return moment.strftime("%Y-%m-%d")


def _next_id(state, kind):
    state["counters"][kind] += 1
    return state["counters"][kind]


def _expire_approvals(state, now):
    expired = 0
    for approval in state["approvals"]:
        if approval["status"] != "pending":
            continue
        created = _parse(approval["createdAt"])
        if now - created > timedelta(hours=APPROVAL_TTL_HOURS):
            approval["status"] = "expired"
            expired += 1
    return expired


def _members(state):
    raw = state["preferences"].get("household members", "")
    return [m.strip() for m in raw.split(",") if m.strip()]


def _freq_days(text):
    lowered = text.lower()
    match = re.search(r"every\s+(\d+)\s+days?", lowered)
    if match:
        return int(match.group(1))
    match = re.search(r"every\s+(\d+)\s+weeks?", lowered)
    if match:
        return int(match.group(1)) * 7
    if "every other day" in lowered:
        return 2
    if "every day" in lowered or "daily" in lowered:
        return 1
    if "every week" in lowered or "weekly" in lowered:
        return 7
    if "every month" in lowered or "monthly" in lowered:
        return 30
    if "every year" in lowered or "yearly" in lowered or "annually" in lowered:
        return 365
    return None


def _strip_freq(text):
    cleaned = re.sub(r"every\s+\d+\s+(days?|weeks?)", "", text, flags=re.I)
    cleaned = re.sub(r"every\s+(other\s+day|day|week|month|year)", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\b(daily|weekly|monthly|yearly|annually)\b", "", cleaned, flags=re.I)
    return re.sub(r"\s+", " ", cleaned).strip(" ,.")


def _find(items, needle, key="title"):
    needle = needle.lower().strip()
    for item in items:
        if item[key].lower() == needle:
            return item
    for item in items:
        if needle and needle in item[key].lower():
            return item
    for item in items:
        if item[key].lower() in needle and item[key]:
            return item
    return None


def _chore_line(chore, now):
    due = _parse(chore["nextDue"])
    delta = (due.date() - now.date()).days
    when = "due today" if delta == 0 else (
        f"overdue by {-delta} day(s)" if delta < 0 else f"due in {delta} day(s)")
    who = chore["assignee"] or "unassigned"
    room = f" ({chore['room']})" if chore["room"] else ""
    streak = f", streak {chore['streak']}" if chore["streak"] else ""
    return (f"#{chore['id']} {chore['title']}{room} every {chore['freqDays']} "
            f"day(s), {who}, {when}{streak}")


def _low_stock(state):
    return [p for p in state["pantry"] if p["qty"] <= p["lowAt"]]


def _expiring(state, now, days=7):
    out = []
    for item in state["pantry"]:
        if not item.get("expires"):
            continue
        delta = (_parse(item["expires"]).date() - now.date()).days
        if delta <= days:
            out.append((item, delta))
    return sorted(out, key=lambda pair: pair[1])


def briefing(state, now):
    lines = [f"Home briefing for {_day(now)}."]
    due = [c for c in state["chores"] if _parse(c["nextDue"]).date() <= now.date()]
    if due:
        lines.append("Chores due now:")
        lines += [f"  - {_chore_line(c, now)}" for c in due]
    else:
        lines.append("No chores due today.")
    maint = [m for m in state["maintenance"]
             if (_parse(m["nextDue"]).date() - now.date()).days <= 14]
    if maint:
        lines.append("Maintenance coming up:")
        for item in maint:
            delta = (_parse(item["nextDue"]).date() - now.date()).days
            lines.append(f"  - {item['title']}: {'overdue' if delta < 0 else f'in {delta} day(s)'}")
    low = _low_stock(state)
    if low:
        lines.append("Pantry running low: " + ", ".join(
            f"{p['name']} ({p['qty']} {p['unit']})" for p in low))
    expiring = _expiring(state, now)
    if expiring:
        lines.append("Expiring soon: " + ", ".join(
            f"{p['name']} ({'expired' if d < 0 else f'{d} day(s) left'})"
            for p, d in expiring))
    open_shop = [s for s in state["shopping"] if not s["bought"]]
    lines.append(f"Shopping list: {len(open_shop)} item(s) to buy.")
    due_reminders = [r for r in state["reminders"]
                     if not r["done"] and _parse(r["due"]) <= now]
    if due_reminders:
        lines.append("Reminders due: " + "; ".join(r["title"] for r in due_reminders))
    open_follow = [f for f in state["followUps"] if not f["done"]]
    if open_follow:
        lines.append("Open follow ups: " + "; ".join(f["title"] for f in open_follow))
    pending = [a for a in state["approvals"] if a["status"] == "pending"]
    if pending:
        lines.append(f"{len(pending)} approval(s) waiting in your inbox.")
    return "\n".join(lines)


def _request_approval(state, now, kind, title, risk, consequence):
    approval = {
        "id": _next_id(state, "approval"), "kind": kind, "title": title,
        "risk": risk, "consequence": consequence, "status": "pending",
        "createdAt": _iso(now), "snoozedUntil": None,
    }
    state["approvals"].append(approval)
    return approval


def _approval_line(approval):
    return (f"#{approval['id']} [{approval['risk']} risk] {approval['title']}\n"
            f"  Consequence: {approval['consequence']}\n"
            f"  Reply: approve {approval['id']}, edit {approval['id']}: new title, "
            f"reject {approval['id']}, or snooze {approval['id']}")


def _apply_approval(state, approval):
    kind = approval["kind"]
    if kind == "delete_all_chores":
        count = len(state["chores"])
        state["chores"] = []
        return f"Deleted all {count} chore(s). Verified: {len(state['chores'])} chores remain."
    if kind == "clear_pantry":
        count = len(state["pantry"])
        state["pantry"] = []
        return f"Cleared {count} pantry item(s). Verified: pantry is empty."
    if kind == "clear_memory":
        count = len(state["preferences"])
        state["preferences"] = {}
        return f"Cleared {count} remembered preference(s). Verified: memory is empty."
    return "Nothing to apply for that approval kind."


HELP = """HomePilot commands (plain words work):
- remember my household members are Aryan, Sam / what do you remember / forget household members
- add chore: vacuum living room every 7 days for Aryan
- add chore wash dishes daily in kitchen
- list chores / chores due / done chore vacuum / rotate chores / cleaning plan
- add to shopping list milk x2 / shopping list / bought milk / clear bought items
- pantry add rice 5 kg low at 1 expires 2027-01-01 / pantry list / use rice 1
- low stock / expiring soon / what can i cook
- maintenance add replace hvac filter every 90 days / maintenance list / done maintenance hvac filter
- remind me to water plants tomorrow / reminders / done reminder water
- track follow up landlord repair / follow ups / resolve follow up landlord
- delete all chores / clear pantry / clear memory (these ask for approval first)
- approvals / approve 1 / edit 1: new title / reject 1 / snooze 1
- briefing / home stats / help
Anything else goes to Gemini when a key is set, or clearly labelled offline demo mode."""


def _gemini(question, preferences):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    prompt = ("You are HomePilot, a home helper assistant built by "
              "Aryanmouli Cherupalli. Answer in plain words, never invent "
              "facts, and say clearly when you are unsure. User "
              f"preferences: {json.dumps(preferences)}.\n\nUser: {question}")
    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-2.5-flash:generateContent",
        data=json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode())
        return payload["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        return None


def handle(state, command, now=None, gemini_answer=None, mode=None):
    now = _now(now)
    text = (command or "").strip()
    lowered = text.lower()
    expired = _expire_approvals(state, now)
    note = f"\n({expired} stale approval(s) expired after {APPROVAL_TTL_HOURS} hours.)" if expired else ""

    def result(tool, plan, reply, verified=True, result_mode=None):
        return {"state": state, "tool": tool, "plan": plan,
                "reply": reply + note, "verified": verified,
                "mode": result_mode or mode or (
                    "live" if os.environ.get("GEMINI_API_KEY") else "demo")}

    if not text or lowered in ("help", "commands", "what can you do"):
        return result("help", "show the command list", HELP)

    if lowered in ("briefing", "daily briefing", "home briefing", "today"):
        return result("briefing", "build today's home briefing", briefing(state, now))

    match = re.match(r"remember (?:that )?my (.+?) (?:is|are) (.+)", text, re.I)
    if match:
        key, value = match.group(1).strip().lower(), match.group(2).strip()
        state["preferences"][key] = value
        verified = state["preferences"].get(key) == value
        return result("memory", f"remember {key}", f"Remembered: your {key} is {value}.", verified)

    if lowered in ("what do you remember", "show memory", "my preferences"):
        if not state["preferences"]:
            return result("memory", "show remembered preferences",
                          "I remember nothing yet. Try: remember my household members are Aryan, Sam")
        lines = [f"- your {k}: {v}" for k, v in sorted(state["preferences"].items())]
        return result("memory", "show remembered preferences",
                      "Here is what I remember:\n" + "\n".join(lines))

    match = re.match(r"forget (?:my )?(.+)", text, re.I)
    if match and "chore" not in lowered:
        key = match.group(1).strip().lower()
        if key in state["preferences"]:
            del state["preferences"][key]
            return result("memory", f"forget {key}", f"Forgot your {key}.",
                          key not in state["preferences"])
        return result("memory", f"forget {key}", f"I had nothing remembered for {key}.", False)

    if lowered in ("approvals", "approval inbox", "pending approvals"):
        pending = [a for a in state["approvals"] if a["status"] == "pending"]
        if not pending:
            return result("approvals", "list the approval inbox", "Your approval inbox is empty.")
        return result("approvals", "list the approval inbox",
                      "Waiting for your yes:\n" + "\n".join(_approval_line(a) for a in pending))

    match = re.match(r"(approve|reject|snooze) (\d+)", lowered)
    if match:
        action, approval_id = match.group(1), int(match.group(2))
        approval = next((a for a in state["approvals"] if a["id"] == approval_id), None)
        if not approval or approval["status"] != "pending":
            return result("approvals", f"{action} approval {approval_id}",
                          f"No pending approval #{approval_id}. Nothing changed.", False)
        if action == "reject":
            approval["status"] = "rejected"
            return result("approvals", f"reject approval {approval_id}",
                          f"Rejected: {approval['title']}. Nothing was changed.",
                          approval["status"] == "rejected")
        if action == "snooze":
            approval["snoozedUntil"] = _iso(now + timedelta(hours=24))
            approval["createdAt"] = _iso(now)
            return result("approvals", f"snooze approval {approval_id}",
                          f"Snoozed for 24 hours: {approval['title']}.",
                          approval["snoozedUntil"] is not None)
        approval["status"] = "approved"
        outcome = _apply_approval(state, approval)
        return result("approvals", f"approve and apply {approval_id}",
                      f"Approved: {approval['title']}.\n{outcome}")

    match = re.match(r"edit (\d+):\s*(.+)", text, re.I)
    if match:
        approval = next((a for a in state["approvals"]
                         if a["id"] == int(match.group(1))), None)
        if not approval or approval["status"] != "pending":
            return result("approvals", "edit approval", "No pending approval with that number.", False)
        approval["title"] = match.group(2).strip()
        return result("approvals", "edit approval title",
                      "Updated:\n" + _approval_line(approval),
                      approval["title"] == match.group(2).strip())

    for phrase, kind, title, risk, consequence in [
        ("delete all chores", "delete_all_chores", "Delete all chores", "high",
         "Every chore, streak and rotation is removed. This cannot be undone."),
        ("clear pantry", "clear_pantry", "Clear the whole pantry", "high",
         "Every pantry item, quantity and expiry date is removed."),
        ("clear memory", "clear_memory", "Clear all remembered preferences", "medium",
         "Household members and every preference are forgotten."),
    ]:
        if lowered == phrase:
            approval = _request_approval(state, now, kind, title, risk, consequence)
            return result("approvals", f"ask before: {phrase}",
                          "That needs your yes first.\n" + _approval_line(approval),
                          approval["status"] == "pending")

    match = re.match(r"add chore:?\s+(.+)", text, re.I)
    if match:
        body = match.group(1).strip()
        freq = _freq_days(body) or 7
        assignee = ""
        for_match = re.search(r"\bfor\s+([A-Za-z]+)\s*$", body)
        if for_match:
            assignee = for_match.group(1)
            body = body[:for_match.start()].strip()
        room = ""
        room_match = re.search(r"\bin (?:the )?(" + "|".join(ROOMS) + r")\b", body, re.I)
        if room_match:
            room = room_match.group(1).lower()
            body = (body[:room_match.start()] + body[room_match.end():]).strip()
        title = _strip_freq(body)
        if not room:
            for known in ROOMS:
                if known in title.lower():
                    room = known
                    break
        if not title:
            return result("chores", "add a chore",
                          "I need a chore name. Try: add chore vacuum every 7 days", False)
        existing = _find(state["chores"], title)
        if existing:
            return result("chores", "add a chore",
                          f"That chore already exists: {_chore_line(existing, now)}", False)
        chore = {"id": _next_id(state, "chore"), "title": title, "room": room,
                 "assignee": assignee, "freqDays": freq,
                 "nextDue": _iso(now), "lastDone": None, "streak": 0, "doneCount": 0}
        state["chores"].append(chore)
        return result("chores", f"add chore {title}",
                      f"Added chore: {_chore_line(chore, now)}. Verified in your chore list.",
                      _find(state["chores"], title) is chore)

    if lowered in ("list chores", "chores", "all chores"):
        if not state["chores"]:
            return result("chores", "list chores",
                          "No chores yet. Try: add chore vacuum living room every 7 days")
        ordered = sorted(state["chores"], key=lambda c: c["nextDue"])
        return result("chores", "list chores",
                      "Your chores:\n" + "\n".join(_chore_line(c, now) for c in ordered))

    if lowered in ("chores due", "due chores", "overdue chores", "what chores are due"):
        due = [c for c in state["chores"] if _parse(c["nextDue"]).date() <= now.date()]
        if not due:
            return result("chores", "list chores due now", "Nothing due. The home is on track.")
        return result("chores", "list chores due now",
                      "Due now:\n" + "\n".join(_chore_line(c, now) for c in due))

    match = re.match(r"done maintenance\s+(.+)", text, re.I)
    if match:
        item = _find(state["maintenance"], match.group(1).strip())
        if not item:
            return result("maintenance", "complete maintenance",
                          f"No maintenance matches '{match.group(1).strip()}'.", False)
        item["lastDone"] = _iso(now)
        item["nextDue"] = _iso(now + timedelta(days=item["freqDays"]))
        return result("maintenance", f"complete {item['title']}",
                      f"Done: {item['title']}. Next due {_day(_parse(item['nextDue']))}. "
                      "Verified against stored state.",
                      _parse(item["nextDue"]).date() > now.date())

    match = re.match(r"done reminder\s+(.+)", text, re.I)
    if match:
        reminder = _find([r for r in state["reminders"] if not r["done"]],
                         match.group(1).strip())
        if not reminder:
            return result("reminders", "complete a reminder", "No open reminder matches that.", False)
        reminder["done"] = True
        return result("reminders", "complete a reminder",
                      f"Reminder done: {reminder['title']}.", reminder["done"])

    match = re.match(r"(?:done chore|mark|finish chore|complete chore)\s+(.+?)(?:\s+done)?$", text, re.I)
    if match:
        chore = _find(state["chores"], match.group(1).strip())
        if not chore:
            return result("chores", "complete a chore",
                          f"No chore matches '{match.group(1).strip()}'. Nothing changed.", False)
        was_overdue = _parse(chore["nextDue"]).date() < now.date()
        chore["streak"] = 1 if was_overdue else chore["streak"] + 1
        chore["doneCount"] += 1
        chore["lastDone"] = _iso(now)
        chore["nextDue"] = _iso(now + timedelta(days=chore["freqDays"]))
        verified = _parse(chore["nextDue"]).date() > now.date()
        return result("chores", f"complete chore {chore['title']}",
                      f"Done: {chore['title']}. Streak {chore['streak']}, "
                      f"done {chore['doneCount']} time(s), next due "
                      f"{_day(_parse(chore['nextDue']))}. Verified against stored state.",
                      verified)

    if lowered in ("rotate chores", "assign chores", "share the chores"):
        members = _members(state)
        if not members:
            return result("chores", "rotate chores across household members",
                          "Tell me who shares the home first: remember my household members are Aryan, Sam",
                          False)
        if not state["chores"]:
            return result("chores", "rotate chores", "No chores to rotate yet.", False)
        ordered = sorted(state["chores"], key=lambda c: c["id"])
        for index, chore in enumerate(ordered):
            chore["assignee"] = members[index % len(members)]
        counts = {m: sum(1 for c in ordered if c["assignee"] == m) for m in members}
        verified = all(c["assignee"] in members for c in ordered)
        summary = ", ".join(f"{m}: {counts[m]}" for m in members)
        return result("chores", "rotate chores across household members",
                      f"Rotated {len(ordered)} chore(s) across {', '.join(members)} ({summary}).\n"
                      + "\n".join(_chore_line(c, now) for c in ordered), verified)

    if lowered in ("cleaning plan", "clean plan", "plan my cleaning"):
        if not state["chores"]:
            return result("chores", "build a cleaning plan",
                          "Add chores first and I will lay out the week by room.", False)
        lines = ["Cleaning plan, next 7 days:"]
        for offset in range(7):
            day = now + timedelta(days=offset)
            todays = []
            for c in state["chores"]:
                due_date = _parse(c["nextDue"]).date()
                if offset == 0 and due_date <= day.date():
                    todays.append(c)
                elif due_date <= day.date() and (day.date() - due_date).days % c["freqDays"] == 0:
                    todays.append(c)
            label = "Today" if offset == 0 else day.strftime("%A")
            if todays:
                lines.append(f"{label} ({_day(day)}): " + "; ".join(
                    f"{c['title']}" + (f" [{c['room']}]" if c["room"] else "")
                    + (f" ({c['assignee']})" if c["assignee"] else "") for c in todays))
            else:
                lines.append(f"{label} ({_day(day)}): free")
        return result("chores", "build a cleaning plan", "\n".join(lines))

    match = re.match(r"(?:add to shopping list|shopping add|buy)\s+(.+)", text, re.I)
    if match:
        body = match.group(1).strip()
        qty = 1
        tail = re.search(r"\bx\s*(\d+)\s*$", body, re.I)
        head = re.match(r"(\d+)\s+(.+)", body)
        if tail:
            qty = int(tail.group(1))
            body = body[:tail.start()].strip()
        elif head:
            qty = int(head.group(1))
            body = head.group(2).strip()
        existing = _find(state["shopping"], body, key="name")
        if existing and not existing["bought"]:
            existing["qty"] += qty
            return result("shopping", f"add {body} to shopping list",
                          f"Updated: {existing['name']} x{existing['qty']} on the list.",
                          existing["qty"] >= qty)
        item = {"id": _next_id(state, "shopping"), "name": body, "qty": qty, "bought": False}
        state["shopping"].append(item)
        return result("shopping", f"add {body} to shopping list",
                      f"Added to shopping list: {body} x{qty}.",
                      _find(state["shopping"], body, key="name") is item)

    if lowered in ("shopping list", "list shopping", "what do i need to buy"):
        open_items = [s for s in state["shopping"] if not s["bought"]]
        if not open_items:
            return result("shopping", "show the shopping list", "Shopping list is empty.")
        store = state["preferences"].get("store", "")
        header = f"Shopping list{f' for {store}' if store else ''}:"
        return result("shopping", "show the shopping list",
                      header + "\n" + "\n".join(f"- {s['name']} x{s['qty']}" for s in open_items))

    match = re.match(r"bought\s+(.+)", text, re.I)
    if match:
        item = _find([s for s in state["shopping"] if not s["bought"]],
                     match.group(1).strip(), key="name")
        if not item:
            return result("shopping", "mark an item bought",
                          f"'{match.group(1).strip()}' is not on the open list.", False)
        item["bought"] = True
        return result("shopping", f"mark {item['name']} bought",
                      f"Bought: {item['name']} x{item['qty']}. "
                      f"{sum(1 for s in state['shopping'] if not s['bought'])} item(s) left.",
                      item["bought"])

    if lowered in ("clear bought items", "clear bought"):
        before = len(state["shopping"])
        state["shopping"] = [s for s in state["shopping"] if not s["bought"]]
        removed = before - len(state["shopping"])
        return result("shopping", "clear bought items",
                      f"Cleared {removed} bought item(s). {len(state['shopping'])} remain.",
                      all(not s["bought"] for s in state["shopping"]))

    match = re.match(r"pantry add\s+(.+)", text, re.I)
    if match:
        body = match.group(1).strip()
        expires = None
        exp_match = re.search(r"expires?\s+(\d{4}-\d{2}-\d{2})", body, re.I)
        if exp_match:
            expires = _iso(_parse(exp_match.group(1) + "T00:00:00Z"))
            body = (body[:exp_match.start()] + body[exp_match.end():]).strip()
        low_at = 1
        low_match = re.search(r"low at\s+(\d+(?:\.\d+)?)", body, re.I)
        if low_match:
            low_at = float(low_match.group(1))
            body = (body[:low_match.start()] + body[low_match.end():]).strip()
        qty, unit = 1, "item"
        qty_match = re.search(r"\b(\d+(?:\.\d+)?)\s*(kg|g|lb|oz|l|ml|packs?|items?|cans?|bottles?)?\s*$", body, re.I)
        if qty_match:
            qty = float(qty_match.group(1))
            unit = (qty_match.group(2) or "item").lower()
            body = body[:qty_match.start()].strip()
        name = body.strip(" ,")
        if not name:
            return result("pantry", "add a pantry item",
                          "Try: pantry add rice 5 kg low at 1", False)
        qty = int(qty) if qty == int(qty) else qty
        low_at = int(low_at) if low_at == int(low_at) else low_at
        existing = _find(state["pantry"], name, key="name")
        if existing:
            existing["qty"] += qty
            if expires:
                existing["expires"] = expires
            return result("pantry", f"restock {name}",
                          f"Restocked {existing['name']}: now {existing['qty']} {existing['unit']}.",
                          existing["qty"] >= qty)
        item = {"id": _next_id(state, "pantry"), "name": name, "qty": qty,
                "unit": unit, "lowAt": low_at, "expires": expires}
        state["pantry"].append(item)
        extra = f", expires {_day(_parse(expires))}" if expires else ""
        return result("pantry", f"add {name} to pantry",
                      f"Pantry: {name} {qty} {unit} (warn at {low_at}){extra}.",
                      _find(state["pantry"], name, key="name") is item)

    if lowered in ("pantry list", "pantry", "list pantry", "what is in my pantry"):
        if not state["pantry"]:
            return result("pantry", "list the pantry",
                          "Pantry is empty. Try: pantry add rice 5 kg low at 1")
        lines = []
        for item in sorted(state["pantry"], key=lambda p: p["name"].lower()):
            flags = []
            if item["qty"] <= item["lowAt"]:
                flags.append("LOW")
            if item.get("expires"):
                delta = (_parse(item["expires"]).date() - now.date()).days
                flags.append(f"expires in {delta} day(s)" if delta >= 0 else "EXPIRED")
            lines.append(f"- {item['name']}: {item['qty']} {item['unit']}"
                         + (f" ({', '.join(flags)})" if flags else ""))
        return result("pantry", "list the pantry", "Pantry:\n" + "\n".join(lines))

    match = re.match(r"use\s+(.+?)\s+(\d+(?:\.\d+)?)$", text, re.I)
    if match:
        item = _find(state["pantry"], match.group(1).strip(), key="name")
        if not item:
            return result("pantry", "use a pantry item",
                          f"'{match.group(1).strip()}' is not in the pantry.", False)
        amount = float(match.group(2))
        if amount > item["qty"]:
            return result("pantry", f"use {item['name']}",
                          f"You only have {item['qty']} {item['unit']} of {item['name']}. "
                          "Nothing changed.", False)
        item["qty"] -= amount
        if item["qty"] == int(item["qty"]):
            item["qty"] = int(item["qty"])
        warning = " That is at or below your low level, add it to the shopping list." \
            if item["qty"] <= item["lowAt"] else ""
        return result("pantry", f"use {amount} of {item['name']}",
                      f"Used {amount:g} {item['unit']} of {item['name']}. "
                      f"{item['qty']} {item['unit']} left.{warning}",
                      item["qty"] >= 0)

    if lowered in ("low stock", "what is running low", "running low"):
        low = _low_stock(state)
        if not low:
            return result("pantry", "check low stock", "Nothing is running low.")
        lines = [f"- {p['name']}: {p['qty']} {p['unit']} (warn at {p['lowAt']})" for p in low]
        return result("pantry", "check low stock",
                      "Running low:\n" + "\n".join(lines)
                      + "\nSay 'add to shopping list <item>' to queue a restock.")

    if lowered in ("expiring soon", "what expires soon", "expiry check"):
        expiring = _expiring(state, now)
        if not expiring:
            return result("pantry", "check expiry dates",
                          "Nothing expires in the next 7 days.")
        lines = [f"- {p['name']}: {'already expired' if d < 0 else f'{d} day(s) left'}"
                 for p, d in expiring]
        return result("pantry", "check expiry dates", "Expiring soon:\n" + "\n".join(lines))

    if lowered in ("what can i cook", "meal ideas", "what should i cook", "cook ideas"):
        have = {p["name"].lower() for p in state["pantry"] if p["qty"] > 0}
        if not have:
            return result("pantry", "suggest meals from the pantry",
                          "Your pantry list is empty, so I will not invent a meal. "
                          "Add items first: pantry add rice 5 kg", False)
        scored = []
        for name, ingredients in RECIPES:
            matched = [i for i in ingredients
                       if any(h == i or h.split()[-1] == i for h in have)]
            missing = [i for i in ingredients if i not in matched]
            scored.append((len(matched), name, matched, missing))
        scored.sort(key=lambda row: -row[0])
        lines = ["Meal ideas from what your pantry actually holds:"]
        for count, name, matched, missing in scored[:4]:
            if count == 0:
                continue
            lines.append(f"- {name}: have {', '.join(matched)}"
                         + (f"; missing {', '.join(missing)}" if missing else "; ready to cook"))
        if len(lines) == 1:
            lines.append("No recipe matches your pantry yet. Add staples like rice, eggs or pasta.")
        return result("pantry", "suggest meals from the pantry", "\n".join(lines))

    match = re.match(r"maintenance add\s+(.+)", text, re.I)
    if match:
        body = match.group(1).strip()
        freq = _freq_days(body) or 90
        title = _strip_freq(body)
        existing = _find(state["maintenance"], title)
        if existing:
            return result("maintenance", "add maintenance",
                          f"Already tracked: {existing['title']}.", False)
        item = {"id": _next_id(state, "maintenance"), "title": title,
                "freqDays": freq, "nextDue": _iso(now + timedelta(days=freq)),
                "lastDone": None}
        state["maintenance"].append(item)
        return result("maintenance", f"track {title}",
                      f"Tracking maintenance: {title} every {freq} day(s), "
                      f"next due {_day(_parse(item['nextDue']))}.",
                      _find(state["maintenance"], title) is item)

    if lowered in ("maintenance list", "maintenance", "home maintenance"):
        if not state["maintenance"]:
            return result("maintenance", "list maintenance",
                          "Nothing tracked. Try: maintenance add replace hvac filter every 90 days")
        lines = []
        for item in sorted(state["maintenance"], key=lambda m: m["nextDue"]):
            delta = (_parse(item["nextDue"]).date() - now.date()).days
            when = f"overdue by {-delta} day(s)" if delta < 0 else f"in {delta} day(s)"
            lines.append(f"- {item['title']} every {item['freqDays']} day(s), due {when}")
        return result("maintenance", "list maintenance", "Maintenance:\n" + "\n".join(lines))

    match = re.match(r"remind me to\s+(.+)", text, re.I)
    if match:
        body = match.group(1).strip()
        due = now + timedelta(days=1)
        in_match = re.search(r"\bin (\d+) days?\b", body, re.I)
        if in_match:
            due = now + timedelta(days=int(in_match.group(1)))
            body = (body[:in_match.start()] + body[in_match.end():]).strip()
        elif "tomorrow" in body.lower():
            body = re.sub(r"\btomorrow\b", "", body, flags=re.I).strip()
        elif "today" in body.lower():
            due = now
            body = re.sub(r"\btoday\b", "", body, flags=re.I).strip()
        title = re.sub(r"\s+", " ", body).strip(" ,.")
        reminder = {"id": _next_id(state, "reminder"), "title": title,
                    "due": _iso(due), "done": False}
        state["reminders"].append(reminder)
        return result("reminders", f"set reminder {title}",
                      f"Reminder set: {title} on {_day(due)}.",
                      reminder in state["reminders"])

    if lowered in ("reminders", "list reminders"):
        open_reminders = [r for r in state["reminders"] if not r["done"]]
        if not open_reminders:
            return result("reminders", "list reminders", "No open reminders.")
        return result("reminders", "list reminders",
                      "Reminders:\n" + "\n".join(
                          f"- {r['title']} ({_day(_parse(r['due']))})"
                          for r in sorted(open_reminders, key=lambda r: r["due"])))

    match = re.match(r"(?:track follow up|follow up on)\s+(.+)", text, re.I)
    if match:
        title = match.group(1).strip()
        follow = {"id": _next_id(state, "followUp"), "title": title,
                  "done": False, "createdAt": _iso(now)}
        state["followUps"].append(follow)
        return result("followups", f"track follow up {title}",
                      f"Tracking follow up: {title}. It stays open until you resolve it.",
                      follow in state["followUps"])

    if lowered in ("follow ups", "open follow ups", "followups"):
        open_follow = [f for f in state["followUps"] if not f["done"]]
        if not open_follow:
            return result("followups", "list follow ups", "No open follow ups.")
        return result("followups", "list follow ups",
                      "Open follow ups:\n" + "\n".join(f"- {f['title']}" for f in open_follow))

    match = re.match(r"resolve follow up\s+(.+)", text, re.I)
    if match:
        follow = _find([f for f in state["followUps"] if not f["done"]],
                       match.group(1).strip())
        if not follow:
            return result("followups", "resolve a follow up", "No open follow up matches that.", False)
        follow["done"] = True
        return result("followups", "resolve a follow up",
                      f"Resolved: {follow['title']}. Closed only now that you confirmed.",
                      follow["done"])

    if lowered in ("home stats", "stats", "house stats"):
        done_total = sum(c["doneCount"] for c in state["chores"])
        lines = [
            "Home stats:",
            f"- chores: {len(state['chores'])} tracked, {done_total} completion(s) logged",
            f"- shopping: {sum(1 for s in state['shopping'] if not s['bought'])} to buy, "
            f"{sum(1 for s in state['shopping'] if s['bought'])} bought",
            f"- pantry: {len(state['pantry'])} item(s), {len(_low_stock(state))} running low",
            f"- maintenance: {len(state['maintenance'])} schedule(s)",
            f"- open follow ups: {sum(1 for f in state['followUps'] if not f['done'])}",
        ]
        return result("stats", "summarize the home", "\n".join(lines))

    answer = gemini_answer if gemini_answer is not None else _gemini(text, state["preferences"])
    if answer:
        return result("gemini", "ask Gemini", answer, True, "live")
    return result(
        "demo", "no local tool matched",
        "Offline demo mode: no working Gemini key, so I will not invent an "
        "answer to that. Every home tool still works offline. Type help to "
        "see them, or set GEMINI_API_KEY for live Gemini answers.",
        False, "demo")
