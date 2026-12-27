# Slack Integration (`POST /slack/events`)

Keeper accepts meeting transcripts from Slack over HTTP via **Slack's Events API** — there is no Socket Mode loop in `run.py`. Slack posts events to `/slack/events` on Keeper's Flask server (port `3000`), which uses `slack-bolt` to verify the request signature and stage a proposal for review in `keeper-web` (ADR-008).

> **Important (ADR-008):** Slack is an **intake and status channel only**. Posting a transcript in Slack extracts and stages a proposal in SQLite (`keeper-staging.db`), then replies with a link to `/app/review?id=<proposal_id>`. **Nothing is written to Docket** and **no `MeetingSeries` is auto-created** from Slack.

---

## How the Connection Works

```
Slack workspace
   │  POST https://<ngrok-host>/slack/events
   │  (Headers: X-Slack-Signature, X-Slack-Request-Timestamp)
   ▼
ngrok (forwards HTTPS → http://localhost:3000)
   │
   ▼
src/keeper-portable/run.py  (Flask route: POST /slack/events)
   │  SlackRequestHandler verifies signing secret + handles url_verification
   ▼
src/keeper-portable/src/keeper/app.py
   │  • app_mention (> 200 chars) → transcript
   │  • message with .txt / .md file → download via SLACK_BOT_TOKEN
   ▼
stage_transcript()
   │  1. Parses Date: header (if present) and calls Claude (extract_commitments.v1)
   │  2. Reads GET /users & Draft Minutes from Docket (non-binding suggestions only)
   │  3. Persists proposal in keeper-staging.db (status: pending_review)
   ▼
Thread reply in Slack with extracted summary + review URL:
   http://localhost:3001/app/review?id=<proposal_id>
```

---

## Local Setup Checklist

### 1. Environment variables (`src/keeper-portable/.env`)
```ini
SLACK_BOT_TOKEN=xoxb-...
SLACK_SIGNING_SECRET=...
KEEPER_WEB_URL=http://localhost:3001
```
In `run.py`, `/slack/events` is only registered when **both** `SLACK_BOT_TOKEN` and `SLACK_SIGNING_SECRET` are set. Check `GET http://127.0.0.1:3000/health` → `"slackEnabled": true`.

### 2. Start ngrok forwarding to port `3000`
```powershell
ngrok http 3000
```
Copy the generated `https://...ngrok-free.app` (or similar) HTTPS URL.

### 3. Configure your Slack App (api.slack.com/apps)
- **Event Subscriptions → Enable Events:** On
- **Request URL:** `https://<your-ngrok-host>/slack/events`
  - Slack immediately sends a `url_verification` challenge; `slack-bolt`'s `SlackRequestHandler` echoes back `challenge` automatically when the signing secret matches.
- **Subscribe to bot events:**
  - `app_mention` — required for pasted transcripts (`@Keeper <transcript>`)
  - `message.channels` — required for `.txt` / `.md` file shares in public channels
  - `message.groups` — *(optional)* file shares in private channels
  - `message.im` — *(optional)* direct-message file shares
- **OAuth & Permissions → Bot Token Scopes:**
  - `app_mentions:read` — receive `@Keeper` mentions
  - `chat:write` — post acknowledgements, staged summaries, and review links in-thread
  - `files:read` — download uploaded `.txt` / `.md` transcripts via `url_private_download`
  - *(Reinstall the app to the workspace after changing scopes.)*

---

## How Keeper Handles Incoming Events

Implementation: [src/keeper/app.py](src/keeper/app.py) and [run.py](run.py).

### Option A — Pasted transcript (`app_mention`)
1. Strips the leading bot mention (`<@U...>`).
2. If the remaining text is **more than 200 characters**, Keeper stages it as a transcript and replies in-thread.
3. If it is **200 characters or fewer**, Keeper replies with short usage instructions.

Example event payload (abbreviated):
```json
{
  "type": "event_callback",
  "event": {
    "type": "app_mention",
    "channel": "C0123456789",
    "ts": "1740600000.000100",
    "text": "<@U0BOTID>\n\nMeeting: Bridge Project Kickoff\nDate: February 26, 2026\n\nSarah: I'll take the lead on the structural assessment and have it done by March 15th..."
  }
}
```

### Option B — Uploaded file (`message` with `files[]`)
1. Ignores events with `bot_id` (prevents reply loops).
2. Checks each attached file's `mimetype`: only `text/plain` (`.txt`) and `text/markdown` (`.md`) are accepted; anything else gets a thread reply asking for `.txt` or `.md`.
3. Downloads `file.url_private_download` with `Authorization: Bearer $SLACK_BOT_TOKEN`.
4. Stages the downloaded text as a proposal with `sourceChannel: "slack"` and `channelRef: "<channel>:<thread_ts>"`, then posts the summary and review link.

Example event payload (abbreviated):
```json
{
  "type": "event_callback",
  "event": {
    "type": "message",
    "channel": "C0123456789",
    "ts": "1740600100.000200",
    "files": [
      {
        "mimetype": "text/plain",
        "url_private_download": "https://files.slack.com/files-pri/.../download/meeting.txt"
      }
    ]
  }
}
```

### URL Verification Challenge (handled automatically)
When configuring or updating the Request URL in Slack:
```json
{
  "type": "url_verification",
  "challenge": "3eZbrw1aBm2rZgRNFdxV2595E9CY3gmdALWMmHkvFXO7tYXAYM8P"
}
```
`SlackRequestHandler` verifies the Slack signature and responds with HTTP `200` and the `challenge` value.

---

## Troubleshooting

| Symptom | Cause / Fix |
|---|---|
| `GET /health` shows `"slackEnabled": false` | `SLACK_BOT_TOKEN` or `SLACK_SIGNING_SECRET` is missing/empty in `src/keeper-portable/.env`. |
| Slack Request URL verification fails (`401`) | `SLACK_SIGNING_SECRET` doesn't match the Slack app's **Basic Information → Signing Secret**. |
| Slack Request URL verification fails (`404` / timeout) | ngrok isn't running on port `3000`, the URL changed after restarting ngrok, or `/slack/events` path was omitted. |
| File upload replies *"Couldn't download the file"* | Missing `files:read` OAuth scope or app not reinstalled after adding the scope. |
| Mentions shorter than ~200 chars get the help reply | Intentional threshold in `app.py` (`len(text) > 200`); paste the full transcript or attach a `.txt`/`.md` file. |
| Nothing appears in Docket after Slack replies | Expected (ADR-008). Open the link posted in Slack (or `http://127.0.0.1:3001/app/review`) to review and commit. |
| Slow Slack/API response (3s timeout retries) | Keep an eye on ngrok/Keeper logs — if extraction takes longer than Slack's 3-second ack window, Slack may retry the event. Consider moving extraction to a background worker if duplicate staged proposals appear. |
