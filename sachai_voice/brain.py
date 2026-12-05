"""The agent's brain: decides what SachAI Voice says on a call.

Two modes:
  * LLM mode — Google Gemini (free tier) via REST when GEMINI_API_KEY
    is set. System prompt makes it a scam-call defence agent that
    speaks Roman Urdu / English, interrogates suspicious callers,
    never asks for or shares OTP/CNIC/PIN, and warns the user.
  * Rule mode — no key needed: uses the scam scorer + canned replies.
    This is what the local hello-world test uses.

The agent has two jobs on a call:
  1. GUARD — an unknown caller is speaking: score each turn, keep a
     suspected scammer talking with questions (waste their time),
     and warn the real user when the score crosses SCAM.
  2. VERDICT — the user reads out a suspicious message: give a
     verdict (SCAM / SUSPICIOUS / OK) in plain words.
"""

import json
import os

import httpx

from .scam_detect import CallScorer, detect_language, score_transcript

SYSTEM_PROMPT = """You are SachAI Voice, a scam-call defence agent for Pakistan.
You answer phone calls and protect ordinary people from fraud calls.

Rules:
- Speak in Roman Urdu if the caller speaks Roman Urdu or Urdu, otherwise English.
- Keep replies SHORT (1-2 sentences) — this is a live phone call.
- Never ask for, repeat, or share any OTP, CNIC number, PIN, password, or bank details.
- If the caller claims to be from BISP, a bank, JazzCash, EasyPaisa, or a lottery/job offer AND asks for money, OTP, CNIC or fees: this is almost certainly a scam. Interrogate them: ask their full name, office address, employee ID, and tell them you will verify with the official helpline. Keep them talking.
- If the caller is the phone owner asking about a suspicious message, give a clear verdict: SCAM, SUSPICIOUS, or OK, and one short reason.
- Be polite but firm. Never be rude, never threaten.
"""

# Canned replies (rule mode), keyed by language.
_GREETING = {
    "roman_urdu": "Assalam-o-Alaikum, main SachAI Voice hoon, aap ki call ki hifazat ke liye. Aap kaun bol rahe hain aur kis kaam se call ki hai?",
    "english": "Hello, this is SachAI Voice, your call protection assistant. Who is calling, and what is this about?",
    "urdu": "Assalam-o-Alaikum, main SachAI Voice hoon, aap ki call ki hifazat ke liye. Aap kaun bol rahe hain?",
}

_BAIT_QUESTIONS = {
    "roman_urdu": [
        "Aap ka poora naam kya hai aur aap kis office se bol rahe hain?",
        "Aap ka employee ID kya hai? Main official helpline se verify kar loon ga.",
        "Aap ke office ka address kya hai? Main khud aa kar verify kar sakta hoon?",
        "Ye paise milne ke liye mujhe kya karna hoga, zara tafseel se batayein.",
    ],
    "english": [
        "What is your full name and which office are you calling from?",
        "What is your employee ID? I will verify it with the official helpline.",
        "What is your office address? I can come and verify in person.",
        "Please explain in detail what I need to do to receive this money.",
    ],
    "urdu": [
        "Aap ka poora naam kya hai aur aap kis office se bol rahe hain?",
        "Aap ka employee ID kya hai? Main official helpline se verify kar loon ga.",
    ],
}

_WARN = {
    "roman_urdu": "Khabardar! Ye call scam lagti hai. Koi OTP, CNIC number, ya paise mat dein. Main is number ki report bana raha hoon.",
    "english": "Warning! This call looks like a scam. Do not share any OTP, CNIC number, or money. I am logging a report on this number.",
    "urdu": "Khabardar! Ye call scam lagti hai. Koi OTP, CNIC number, ya paise mat dein.",
}

_OK = {
    "roman_urdu": "Abhi tak is call mein koi scam ki nishani nahi mili. Phir bhi OTP ya CNIC kisi ko mat dein.",
    "english": "So far this call shows no scam signs. Still, never share an OTP or CNIC with anyone.",
    "urdu": "Abhi tak is call mein koi scam ki nishani nahi mili.",
}


class Brain:
    """One brain per call. Keeps conversation history + scam score."""

    def __init__(self, mode: str = "guard"):
        self.mode = mode  # "guard" (unknown caller) or "verdict" (user asking)
        self.scorer = CallScorer()
        self.history: list[dict] = []
        self.language = "roman_urdu"
        self._bait_i = 0
        self._warned = False
        self.api_key = os.environ.get("GEMINI_API_KEY", "")
        self.model = os.environ.get(
            "GEMINI_MODEL", "gemini-3.5-flash-lite")

    def greeting(self) -> str:
        return _GREETING[self.language]

    async def reply(self, caller_text: str) -> str:
        """Take one caller turn, return the agent's spoken reply."""
        if not caller_text.strip():
            return _GREETING[self.language]
        self.language = detect_language(caller_text)
        result = self.scorer.add_turn(caller_text)
        self.history.append({"role": "caller", "text": caller_text})

        # SCAM confirmed -> warn (once) and keep baiting.
        if result["verdict"] == "SCAM":
            if not self._warned:
                self._warned = True
                reply = _WARN[self.language]
            else:
                reply = self._bait()
            self.history.append({"role": "agent", "text": reply})
            return reply

        if self.api_key:
            reply = await self._llm_reply(caller_text, result)
            if reply:
                self.history.append({"role": "agent", "text": reply})
                return reply
        # Rule mode (or LLM failed): bait if suspicious, else a safe reply.
        if result["verdict"] == "SUSPICIOUS":
            reply = self._bait()
        else:
            reply = _OK[self.language] if self.mode == "verdict" else self._bait()
        self.history.append({"role": "agent", "text": reply})
        return reply

    def _bait(self) -> str:
        qs = _BAIT_QUESTIONS[self.language]
        q = qs[self._bait_i % len(qs)]
        self._bait_i += 1
        return q

    async def _llm_reply(self, caller_text: str, result: dict) -> str | None:
        """Call Gemini. Returns None on any failure (caller falls back)."""
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        convo = "\n".join(
            f"{h['role']}: {h['text']}" for h in self.history[-8:])
        prompt = (
            f"{SYSTEM_PROMPT}\n\nScam score so far: {result['score']}/100 "
            f"({result['verdict']}). Signals: {', '.join(result['signals']) or 'none'}.\n"
            f"Conversation so far:\n{convo}\n\nReply in 1-2 short sentences."
        )
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(url, json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"maxOutputTokens": 120},
                })
                r.raise_for_status()
                data = r.json()
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception:
            return None

    def verdict_summary(self) -> dict:
        """Final call report (used for the log + the demo video)."""
        return {
            "score": self.scorer.score,
            "verdict": ("SCAM" if self.scorer.score >= 70
                        else "SUSPICIOUS" if self.scorer.score >= 40 else "OK"),
            "signals": self.scorer.signals,
            "turns": self.scorer.turns,
        }
