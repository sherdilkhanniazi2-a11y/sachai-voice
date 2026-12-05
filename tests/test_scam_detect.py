"""Tests for the scam-transcript scorer."""

from sachai_voice.scam_detect import CallScorer, score_transcript


def test_bisp_scam_is_scam():
    r = score_transcript(
        "Assalam-o-Alaikum, main BISP se bol raha hoon, aap ki 8171 wali "
        "qist 13500 aayi hai, apna CNIC number aur OTP bata dein.")
    assert r["verdict"] == "SCAM", r
    assert r["score"] >= 70


def test_bank_otp_scam_is_scam():
    r = score_transcript(
        "Sir, I am calling from the bank, your account will be blocked "
        "today, please share your OTP and PIN to verify.")
    assert r["verdict"] == "SCAM", r


def test_lottery_scam_is_scam():
    r = score_transcript(
        "Mubarak ho, aap ne lottery jeet li hai, inaam lene ke liye "
        "pehle 5000 rupees registration fee bhejo.")
    assert r["verdict"] == "SCAM", r


def test_innocent_call_is_ok():
    r = score_transcript(
        "Hello, this is Ahmed from the pharmacy, your medicine order "
        "is ready for pickup today.")
    assert r["verdict"] == "OK", r
    assert r["score"] < 40


def test_cumulative_scorer_builds_up():
    s = CallScorer()
    r1 = s.add_turn("Hello, I am calling from BISP.")
    # One mention alone is not enough to condemn the call (score 30 = OK).
    assert r1["score"] == 30 and r1["verdict"] == "OK", r1
    r2 = s.add_turn("Please tell me your CNIC number to verify.")
    assert r2["verdict"] == "SCAM", r2
    assert r2["turns"] == 2
