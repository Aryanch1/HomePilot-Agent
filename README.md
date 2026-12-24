# HomePilot Agent

A Jarvis like home helper assistant built by Aryanmouli Cherupalli. You talk to it in plain words. It plans the tool call, uses its tools, reports back, and verifies every change against stored state before calling anything done.

HomePilot runs the quiet systems of a home: recurring chores shared fairly across the people who live there, a weekly cleaning plan by room, a shopping list, a pantry that warns before things run out or expire, meal ideas built only from what your pantry actually holds, and maintenance schedules so filters and batteries never slip. Destructive actions wait in an approval inbox with a risk label and a plain consequence line. Nothing is ordered, bought, or sent anywhere.

## Who it helps

Anyone sharing a home who is tired of carrying chores, groceries, and upkeep in their head. Roommates splitting work, couples dividing the week, or one person who wants the house to run itself a little more.

## What it does

- Chores in plain words: `add chore: vacuum living room every 7 days`, `add chore wash dishes daily in kitchen`. Rooms, frequency, and assignees are parsed for you. Duplicate chores are refused.
- Fair rotation: tell it `remember my household members are Aryan, Sam`, then `rotate chores` shares every chore evenly. Streaks reward finishing on time and reset honestly when a chore goes overdue.
- A cleaning plan for the next 7 days, by room and person, with daily chores recurring on every day they belong.
- A shopping list with quantities that merge, `bought milk` check offs, and one command to clear what is done.
- A pantry with real quantities: `pantry add rice 5 kg low at 1 expires 2027-01-01`, `use rice 1`, low stock warnings, and expiry alerts. Using more than you have is refused, never faked.
- `what can i cook` suggests meals from your actual pantry, listing what you have and what is missing. An empty pantry gets an honest answer, not an invented meal.
- Maintenance schedules: `maintenance add replace hvac filter every 90 days`, with due warnings in the daily briefing.
- Preference memory you can view, forget item by item, or clear behind an approval.
- An approval inbox for destructive actions (delete all chores, clear pantry, clear memory) with risk labels, consequence lines, approve, edit, reject, and snooze, and 48 hour expiry for stale requests.
- Plain language reminders, follow up tracking that closes only when you resolve it, home stats, and a daily briefing covering chores due, maintenance, low stock, expiry, shopping, reminders, and follow ups.
- Voice input and voice output where the platform allows, with typed fallback that says so plainly.

## How it works

One agent loop, two engines with identical behavior: Python for desktop (`desktop/agent.py`, standard library only) and JavaScript for mobile and web (`lib/engine.js`). Each command is understood, planned, run through a named tool, and verified against stored state before the reply claims success.

Gemini governs general questions when a key is present. The key is read from the `GEMINI_API_KEY` environment variable on desktop and web, or pasted into the mobile app where it stays on the device. It is never embedded in code. With no working key, HomePilot runs in clearly labelled offline demo mode: every home tool still works, and general questions get an honest refusal instead of an invented answer.

## Run it

### Windows desktop (exe)

Download `HomePilot.exe` from the [exe release](https://github.com/Aryanch1/HomePilot-Agent/releases/tag/exe-v1.0.0) and double click it. No install needed. The exe is unsigned, so Windows SmartScreen may ask you to confirm the first time: choose More info, then Run anyway. For live Gemini answers, set `GEMINI_API_KEY` in your environment before launching.

### Android (APK)

Download `HomePilot.apk` from the [APK release](https://github.com/Aryanch1/HomePilot-Agent/releases/tag/apk-v1.0.0) and install it. The build is signed with a debug key, so Android may ask you to allow installing from your browser or files the first time. Paste your free Gemini key in the app for live answers, or use every home tool offline.

### From source

Desktop command line (Python 3.10 or newer, no packages needed):

```bash
python desktop/cli.py "add chore: vacuum living room every 7 days"
python desktop/cli.py            # interactive, type help
```

Mobile and web (Expo):

```bash
npm install
npm run web        # or: npm start, then open on Android or iOS
npm test           # JavaScript engine tests
python -m pytest tests/test_agent.py -q   # Python engine tests
```

## Example session

Real output from a local trial run (full session in `examples/trial-session.txt`):

```text
you> rotate chores
[demo] plan: rotate chores across household members
Rotated 3 chore(s) across Aryan, Sam (Aryan: 2, Sam: 1).
#1 vacuum living room (living room) every 7 day(s), Aryan, due today
#2 wash dishes (kitchen) every 1 day(s), Sam, due today
#3 clean bathroom (bathroom) every 14 day(s), Aryan, due today

you> what can i cook
[demo] plan: suggest meals from the pantry
Meal ideas from what your pantry actually holds:
- Egg fried rice: have rice, eggs, peas; missing soy sauce
- Rice and lentil bowl: have rice; missing lentils, onion, garlic

you> delete all chores
[demo] plan: ask before: delete all chores
That needs your yes first.
#1 [high risk] Delete all chores
  Consequence: Every chore, streak and rotation is removed. This cannot be undone.
```

## Tech used

Python standard library (desktop engine, Tkinter window, CLI), React Native with Expo and TypeScript (Android, iOS, web), Node test runner and pytest (25 Python tests, 18 JavaScript tests), GitHub Actions with PyInstaller for the Windows exe and Expo prebuild for the Android APK, Gemini for general questions with an honest offline fallback.

## License

MIT License. Copyright (c) 2026 Aryanmouli Cherupalli.
