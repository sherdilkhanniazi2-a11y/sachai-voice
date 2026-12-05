# SachAI Voice — Scam-Call Defence Voice Agent

**Twilio Voice AI Hackathon 2027 — Track 1: The Voice AI Agent**
$30,000 prize pool · Track 1 first place $7,500 · Deadline 26 Jan 2027, 06:00 PKT

A real-time voice AI agent that answers phone calls and protects ordinary
Pakistanis from fraud calls. It speaks Roman Urdu / Urdu / English, scores
every caller turn against tested scam patterns (BISP 8171, bank OTP, lottery,
job fees, crypto doubling, JazzCash fraud), warns the user when a call is a
scam, and keeps suspected scammers talking with verification questions —
wasting their time instead of the victim's money.

Built on **Twilio Conversation Relay** (Twilio handles speech recognition,
text-to-speech and turn-taking; this server is the brain) with **Google
Gemini** as the LLM and a rule-based fallback that works with no API key.

## How it works

```
Caller --phone--> Twilio number --Conversation Relay (wss)--> this server
                        |                                  |
                        | STT transcript (prompt)          | Gemini / rules
                        | TTS tokens (text)                | scam scoring
```

1. Call comes in → `/voice` TwiML connects it to Conversation Relay.
2. Twilio streams transcripts (`prompt` events) to `/relay` WebSocket.
3. The brain scores each turn (cumulative 0–100) and replies:
   - **SCAM (70+)**: warns the user out loud, keeps baiting the scammer.
   - **SUSPICIOUS (40–69)**: asks verification questions (name, office,
     employee ID, "I will verify with the official helpline").
   - **OK (<40)**: normal conversation.
4. Pressing **1** on the keypad hears the verdict + score so far.

## Run locally (no Twilio account needed)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn server:app --host 0.0.0.0 --port 8000
```

Hello-world test (simulates a Twilio Conversation Relay session with a
staged BISP scam call — no Twilio account, no phone call needed):

```bash
python tests/test_relay_sim.py
python -m pytest tests/test_scam_detect.py -q
```

## Deploy for a real call

1. Deploy this server somewhere with a public `wss://` URL.
2. Set `RELAY_WSS_URL` to that URL and `GEMINI_API_KEY` for LLM replies.
3. In Twilio: buy/configure a phone number, set its voice webhook to
   `https://YOUR-SERVER/voice` (POST).
4. Call the number. For a trial account, use `/voice-ivr` instead
   (Conversation Relay is not available on trial accounts — see STATUS.md).

## Files

- `server.py` — FastAPI app: `/voice`, `/voice-ivr`, `/relay`, `/health`
- `sachai_voice/scam_detect.py` — transcript scoring (BISP/OTP/lottery/…)
- `sachai_voice/brain.py` — Gemini LLM + rule-based fallback replies
- `sachai_voice/relay.py` — Conversation Relay WebSocket protocol
- `tests/` — scorer unit tests + simulated-relay hello-world test
- `STATUS.md` — rules verified, idea, build status, what is still needed

## License

MIT — see `LICENSE`. By Sher Dil Khan, Lahore, Pakistan.
