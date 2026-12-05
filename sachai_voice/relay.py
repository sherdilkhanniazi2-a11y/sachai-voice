"""Twilio Conversation Relay WebSocket protocol handler.

Twilio -> us (JSON):
  setup    {callSid, from, to, customParameters} — sent on connect
  prompt   {voicePrompt, last, confidence}       — caller finished speaking
  interrupt{}                                    — caller interrupted TTS
  dtmf     {digit}                               — keypad press
  error    {description}

Us -> Twilio (JSON):
  text     {token, last, lang, interruptible}    — streamed TTS
  end      {}                                    — hang up

Docs: twilio.com/docs/voice/conversationrelay/websocket-messages
One Brain per call. On `setup` we do NOT speak yet — Twilio plays the
`welcomeGreeting` from TwiML first. On each final `prompt` we reply
with streamed text tokens.
"""

import json

from .brain import Brain


class RelaySession:
    def __init__(self, send):
        self.send = send  # async callable taking a dict
        self.brain = Brain()
        self.call_sid = None
        self.caller = None
        self._speaking = False

    async def handle(self, raw: str):
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError:
            return
        mtype = msg.get("type")

        if mtype == "setup":
            self.call_sid = msg.get("callSid")
            self.caller = msg.get("from")
            # Twilio plays welcomeGreeting; nothing to send yet.
            return

        if mtype == "prompt":
            # Only answer final transcripts (last=True); partials are ignored
            # so we don't talk over the caller.
            if not msg.get("last", True):
                return
            text = (msg.get("voicePrompt") or "").strip()
            if not text:
                return
            reply = await self.brain.reply(text)
            await self._speak(reply)
            return

        if mtype == "interrupt":
            # Caller interrupted our TTS: stop generating further tokens.
            self._speaking = False
            return

        if mtype == "dtmf":
            # Press 1 = hear the verdict so far; anything else ignored.
            if msg.get("digit") == "1":
                summary = self.brain.verdict_summary()
                await self._speak(
                    f"Abhi tak is call ka score {summary['score']} hai, "
                    f"verdict: {summary['verdict']}.")
            return

        if mtype == "error":
            return
        # Unknown types are ignored (protocol is forward-compatible).

    async def _speak(self, text: str):
        """Stream the reply as text tokens, sentence by sentence so Twilio
        starts speaking before the whole reply is ready."""
        self._speaking = True
        # Split into small chunks; mark the last one last=True.
        chunks = [c.strip() for c in text.replace("؟", ".").split(".") if c.strip()]
        if not chunks:
            chunks = [text]
        for i, chunk in enumerate(chunks):
            if not self._speaking:
                break  # interrupted mid-reply
            await self.send({
                "type": "text",
                "token": chunk + ". ",
                "last": i == len(chunks) - 1,
                "interruptible": True,
            })
        self._speaking = False
