"""SachAI Voice — Twilio Conversation Relay server.

Endpoints:
  GET  /health      — liveness check
  POST /voice       — TwiML: connects the call to Conversation Relay
                      (needs an upgraded Twilio account; Conversation
                      Relay is NOT available on trial accounts)
  POST /voice-ivr   — TwiML fallback for trial accounts: plain
                      <Gather> IVR that asks the caller to speak, then
                      reads the verdict with <Say>. Works with the 75
                      free trial minutes, no upgrade needed.
  WS   /relay       — Conversation Relay WebSocket (wss:// in production)

Run locally:
  uvicorn server:app --host 0.0.0.0 --port 8000
  (set GEMINI_API_KEY for LLM replies; without it the rule-based
  brain answers, which is enough for the hello-world test.)
"""

import os

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse

from sachai_voice.relay import RelaySession

RELAY_URL = os.environ.get(
    "RELAY_WSS_URL", "wss://YOUR-SERVER.example.com/relay")

GREETING = (
    "Assalam-o-Alaikum, main SachAI Voice hoon, aap ki call ki hifazat "
    "ke liye. Aap kaun bol rahe hain aur kis kaam se call ki hai?"
)

app = FastAPI(title="SachAI Voice")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "sachai-voice"}


@app.post("/voice")
async def voice():
    """Main entry: hand the call to Conversation Relay."""
    return PlainTextResponse(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        "  <Connect>\n"
        f'    <ConversationRelay url="{RELAY_URL}" '
        'language="en-US" voice="Google.en-US-Neural2-F" '
        'transcriptionProvider="google" speechModel="telephony" '
        'interruptible="true" dtmfDetection="true" '
        f'welcomeGreeting="{GREETING}" />\n'
        "  </Connect>\n"
        "</Response>\n",
        media_type="application/xml",
    )


@app.post("/voice-ivr")
async def voice_ivr():
    """Trial-account fallback: Gather speech, then speak a verdict.

    Twilio posts the transcript to /voice-ivr-result; that endpoint
    scores it and replies with <Say>. No Conversation Relay needed,
    so this runs on a free trial account.
    """
    return PlainTextResponse(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        f"  <Say>{GREETING}</Say>\n"
        '  <Gather input="speech" timeout="5" speechTimeout="auto" '
        'action="/voice-ivr-result" method="POST" language="en-US" />\n'
        "  <Say>Maaf kijiye, maine suna nahi. Khuda Hafiz.</Say>\n"
        "</Response>\n",
        media_type="application/xml",
    )


@app.post("/voice-ivr-result")
async def voice_ivr_result(SpeechResult: str = "", Confidence: float = 0.0):
    from sachai_voice.scam_detect import score_transcript

    result = score_transcript(SpeechResult or "")
    if result["verdict"] == "SCAM":
        say = ("Khabardar! Ye call scam lagti hai. Koi OTP, CNIC number, "
               "ya paise mat dein.")
    elif result["verdict"] == "SUSPICIOUS":
        say = ("Hoshiyar rahiye, is call mein kuch mashkook baatein hain. "
               "OTP ya CNIC kisi ko mat dein.")
    else:
        say = ("Abhi tak is call mein koi scam ki nishani nahi mili. "
               "Phir bhi OTP ya CNIC kisi ko mat dein.")
    return PlainTextResponse(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        f"  <Say>{say}</Say>\n"
        "</Response>\n",
        media_type="application/xml",
    )


@app.websocket("/relay")
async def relay(ws: WebSocket):
    await ws.accept()
    session = RelaySession(send=lambda msg: ws.send_json(msg))
    try:
        while True:
            raw = await ws.receive_text()
            await session.handle(raw)
    except WebSocketDisconnect:
        pass
