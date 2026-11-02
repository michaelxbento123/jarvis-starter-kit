# JARVIS Starter Kit

[![Checks](https://github.com/michaelxbento123/jarvis-starter-kit/actions/workflows/checks.yml/badge.svg)](https://github.com/michaelxbento123/jarvis-starter-kit/actions/workflows/checks.yml)

A personal AI assistant that runs a team of specialist agents on your own computer. You talk to the lead AI, JARVIS, by voice or by typing. JARVIS hands work to the right specialist, and anything that matters waits for your approval before it happens.

This repository is a shareable copy of a system I designed, built and use every day. All of my personal data, accounts and keys have been removed. A setup wizard asks for your own details, and every agent and feature can be switched on or off.

## What it does

| Agent | What it does |
| --- | --- |
| JARVIS (lead) | Takes requests by voice or text, sends work to the right specialist, and gives a single morning briefing |
| Coordinator | Sorts inboxes by priority, manages the calendar, drafts replies for approval, and finds local games on free days |
| Ads Strategist | Reports on Google Ads and Google Analytics 4, flags wasted spend, and recommends changes (recommend-only) |
| Social Media Manager | Researches and drafts short explainer videos, schedules approved posts, and follows a written platform-safety rulebook |
| Real Estate Analyst | Researches off-market income properties in the counties you choose and keeps a lead tracker up to date (add-only) |
| Stockbroker | Trades a practice account with simulated money using written rules, and logs the reason for every trade |
| Career Agent | Checks each job against your resume, then tailors a resume and cover letter you review. It never applies for you |
| Fantasy Football | Shows your lineup with live stats, reads screenshots in chat, and watches injuries (advice only) |
| Documenter | Keeps the team's history, open items, a weekly scorecard and system health checks |

## How it's built

- **Lead agent and specialists:** an agent framework (Hermes) running locally, with one plugin that defines each specialist's job, tools and schedule.
- **Bridge:** a Python FastAPI service that connects the agents to real accounts (Gmail, Google Calendar, Google Ads, GA4, YouTube, a posting service and more), runs the scheduler, and streams live updates.
- **Command center:** a React + TypeScript dashboard (Vite, with an Electron desktop wrapper) that also works as a phone app.
- **Voice:** local speech-to-text and text-to-speech, with optional voice cloning.
- **Models:** OpenAI models for reasoning, plus a second, independent model that fact-checks replies about the team's work.

```
You (voice / text / phone)
        |
   Command center (React)  <-- live updates -->  Bridge (FastAPI + scheduler)
                                                    |            |
                                         Lead agent + specialists   Your accounts (read)
                                                    |
                                     Approval gate ("Needs you" queue)  -->  Actions (email, ads, posts)
```

## Built-in safety

- **Approval gates:** sending an email, changing an ad, posting a video and accepting a calendar suggestion all wait in a "Needs you" queue.
- **Recommend-only and advice-only roles:** some agents can suggest but never act.
- **No secrets handled by the AI:** you sign in to every account yourself. Keys live in a local `.env` file the agents never write to, and it is excluded from git.
- **Honest numbers:** agents report only figures they read from a source, and say so when something is unknown.
- **Truth checks:** every resume edit and cover letter claim is checked against your real resume before it is saved.
- **Practice money only:** the trading agent uses a simulated account.
- **Backups first:** anything changed or deleted on your behalf is backed up and logged.
- **Platform safety:** a duplicate-post lock, varied wording and visuals, honest titles with sources, and conservative posting volume.

## Getting started

1. Install **Python 3.12** (python.org) and **Node.js LTS** (nodejs.org).
2. Get an **OpenAI API key** (platform.openai.com).
3. Download this repository (green **Code** button, then **Download ZIP**) and unzip it.
4. Open **SETUP GUIDE.html** in your browser and follow it step by step.
5. Run setup:
   - Mac: right-click **Setup (Mac).command** and choose **Open**.
   - Windows: double-click **Setup (Windows).bat**.
6. Answer the questions: your name, which agents you want, which features to turn on, and your keys.
7. Start it with **Start (Mac).command** or **Start (Windows).bat**.

Run setup again at any time to change your choices. Never share the `.env` file setup creates; it holds your keys.

## Automatic checks

Every change is tested automatically on fresh Mac and Windows machines (GitHub Actions). Each run:

1. Answers the setup wizard's questions with sample answers and personalizes the code.
2. Installs everything and checks every Python file compiles.
3. Builds the dashboard.
4. Starts the background service and checks it answers.
5. On the Mac, opens the dashboard the way an iPhone would (Safari engine, iPhone screen size), checks it loads without errors or sideways scrolling, and saves a screenshot.

The steps that need real accounts or keys (the AI brain, Gmail, voice) are left out, so these checks show the software installs and runs; the full setup experience is still tested by hand.

## Project layout

| Folder | What's in it |
| --- | --- |
| `bridge/` | FastAPI service, scheduler, approvals, voice and account connections |
| `hermes-plugins/jarvis/` | Specialist definitions and their tools |
| `shared/` | Core logic: email triage, calendar, ads analysis, video studio, job fit, leads, trading rules and API clients |
| `ui/` | React + TypeScript command center and Electron wrapper |
| `kit/` | Setup wizard, feature catalog and templates |
| `scripts/` | Scheduled jobs and one-time setup helpers |
| `voice_server/` | Optional local voice-cloning server |
| `tests/` | The automatic setup, service and phone checks |

## Status

This is an ongoing personal build, shared as a portfolio piece and a starting point for others. It has been used daily on macOS. Windows support is included but has not yet been tested on a real Windows machine.

## License

MIT. See `LICENSE`.
