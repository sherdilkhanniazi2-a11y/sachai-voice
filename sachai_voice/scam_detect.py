"""Scam-pattern scoring for live call transcripts.

Port of the heuristic patterns from Sherdil's SachAI web checker
(github.com/sherdilkhanniazi2-a11y/sachai), adapted for spoken
transcripts in English, Roman Urdu and Urdu script.

Scores a transcript 0-100:
  70+  -> SCAM (very likely a fraud call)
  40-69 -> SUSPICIOUS (warn the user, keep checking)
  0-39 -> OK (no scam signals found)
"""

import re

# (pattern, weight, label) — weights tuned so two strong signals = SCAM.
_PATTERNS = [
    # --- BISP / Ehsaas scams (Pakistan's #1 phone scam) ---
    (r"\b8171\b", 35, "BISP 8171 number mentioned"),
    (r"\bbisp\b", 30, "BISP mentioned"),
    (r"\behsaas\b", 25, "Ehsaas program mentioned"),
    (r"\bbenazir\b", 25, "Benazir Income Support mentioned"),
    (r"13500|13,500|25,000|25000", 15, "Cash amount typical of BISP scam"),
    (r"qist|installment.*mil|paise.*milenge|paisa.*aaya", 15, "Promised cash installment"),
    # --- Bank / OTP scams ---
    (r"\botp\b", 35, "OTP asked for"),
    (r"one time password|one-time password", 35, "OTP asked for"),
    (r"account.*(block|band|close|freeze)|band.*account", 30, "Threat: account will be blocked"),
    (r"\bcnic\b.*(number|no|bata|send|verify)|cnic.*do", 30, "CNIC number asked for"),
    (r"\bcnic\b", 10, "CNIC mentioned"),
    (r"\bpin\b.*(bata|send|share|verify)|\bpassword\b.*(bata|send|share)", 30, "PIN/password asked for"),
    (r"bank.*(se|from|ka|ki).*call|state bank|sbp", 10, "Claims to be from a bank"),
    (r"verify.*(account|card|cnic)|verification.*code", 15, "Asks to verify account"),
    # --- Lottery / prize scams ---
    (r"lottery|inaam|in[a']am|prize.*won|jeet.*gaye|mubarak.*jeet", 30, "Lottery/prize claim"),
    (r"lucky draw|congratulations|mubarak ho.*jeet", 25, "Fake prize announcement"),
    # --- Job / visa fee scams ---
    (r"(job|naukri|visa).*(fee|advance|charges|payment)|fee.*(job|visa|training)", 30, "Upfront job/visa fee"),
    (r"registration.*fee|processing.*fee", 25, "Registration/processing fee"),
    # --- Crypto / investment doubling ---
    (r"bitcoin.*double|crypto.*double|double.*(paisa|money|profit)", 30, "Crypto doubling promise"),
    (r"invest.*(double|profit|guarantee)|guaranteed.*profit", 25, "Guaranteed investment profit"),
    # --- Mobile wallet fraud ---
    (r"jazzcash|easypaisa", 15, "Mobile wallet mentioned"),
    (r"(paise|paisa|money).*(bhejo|bhej|send|transfer)", 25, "Asks to send money"),
    # --- Loan scams ---
    (r"(loan|qarz|qarzah).*(easy|foran|approve|bina)", 20, "Easy loan offer"),
    # --- Urgency pressure (scammers rush the victim) ---
    (r"urgent|foran|abhi.*karo|aaj.*hi|last date|time.*kam|jaldi", 10, "Urgency pressure"),
    (r"police|fia|nab|arrest|giraftar", 20, "Threat: police/FIA/arrest"),
]

_ROMAN_URDU_WORDS = {
    "aap", "aapko", "tum", "tumhara", "mera", "mera", "hai", "hain", "kya",
    "karo", "karna", "batao", "bata", "suniye", "sun", "paise", "paisa",
    "bhejo", "bhej", "milenge", "qist", "naukri", "foran", "abhi", "aaj",
    "mubarak", "jeet", "inaam", "bhai", "janab", "sahab", "theek", "acha",
}


def detect_language(text: str) -> str:
    """'roman_urdu' | 'urdu' | 'english' — rough heuristic for replies."""
    if re.search(r"[\u0600-\u06FF]", text):
        return "urdu"
    words = set(re.findall(r"[a-z]+", text.lower()))
    if len(words & _ROMAN_URDU_WORDS) >= 2:
        return "roman_urdu"
    return "english"


def score_transcript(text: str) -> dict:
    """Score one transcript chunk. Returns score, verdict, matched signals."""
    low = text.lower()
    signals = []
    score = 0
    for pattern, weight, label in _PATTERNS:
        if re.search(pattern, low):
            signals.append(label)
            score += weight
    score = min(score, 100)
    if score >= 70:
        verdict = "SCAM"
    elif score >= 40:
        verdict = "SUSPICIOUS"
    else:
        verdict = "OK"
    return {"score": score, "verdict": verdict, "signals": signals}


class CallScorer:
    """Accumulates score across a whole call (scammers reveal themselves
    over several turns)."""

    def __init__(self):
        self.score = 0
        self.signals: list[str] = []
        self.turns = 0

    def add_turn(self, text: str) -> dict:
        result = score_transcript(text)
        self.turns += 1
        for s in result["signals"]:
            if s not in self.signals:
                self.signals.append(s)
        # Cumulative: each new turn's score adds, capped at 100.
        self.score = min(100, self.score + result["score"])
        if self.score >= 70:
            verdict = "SCAM"
        elif self.score >= 40:
            verdict = "SUSPICIOUS"
        else:
            verdict = "OK"
        return {"score": self.score, "verdict": verdict,
                "signals": list(self.signals), "turns": self.turns}
