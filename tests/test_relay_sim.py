"""Hello-world test: simulate a Twilio Conversation Relay session
against the real local server (no Twilio account needed).

Flow: start server -> open WebSocket -> send `setup` -> send a `prompt`
with a staged BISP scam call -> collect `text` tokens the agent speaks.

Run:  python tests/test_relay_sim.py
Exit 0 = the agent answered the scam call correctly.
"""

import asyncio
import json
import os
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import websockets  # noqa: E402

PORT = 8000
BASE = f"http://127.0.0.1:{PORT}"

SCAM_CALL = (
    "Assalam-o-Alaikum, main BISP se bol raha hoon, aap ki 8171 wali "
    "qist 13500 aayi hai, apna CNIC number aur OTP bata dein."
)


def wait_for_server(proc, timeout=20):
    for _ in range(timeout * 2):
        try:
            with urllib.request.urlopen(BASE + "/health", timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        if proc.poll() is not None:
            raise RuntimeError("server exited early")
        time.sleep(0.5)
    raise RuntimeError("server did not start in time")


async def run_conversation():
    async with websockets.connect(f"ws://127.0.0.1:{PORT}/relay") as ws:
        await ws.send(json.dumps({
            "type": "setup", "callSid": "CAtest123",
            "from": "+923001234567", "to": "+15551234567",
        }))
        await ws.send(json.dumps({
            "type": "prompt", "voicePrompt": SCAM_CALL,
            "last": True, "confidence": 0.92,
        }))
        tokens = []
        try:
            while True:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                if msg.get("type") == "text":
                    tokens.append(msg["token"])
                    if msg.get("last"):
                        break
        except asyncio.TimeoutError:
            pass
        return "".join(tokens)


def main():
    env = dict(os.environ)
    env.pop("GEMINI_API_KEY", None)  # rule-based brain for this test
    proc = subprocess.Popen(
        ["/tmp/twilio-venv/bin/uvicorn", "server:app",
         "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for_server(proc)
        reply = asyncio.run(run_conversation())
        print("Caller (staged scammer):", SCAM_CALL)
        print("Agent replied:          ", reply)
        assert reply, "agent sent no reply"
        # A SCAM call must trigger the warning, not a friendly chat reply.
        assert ("Khabardar" in reply or "scam" in reply.lower()
                or "OTP" in reply), f"no scam warning in reply: {reply!r}"
        print("HELLO-WORLD TEST PASSED: agent answered + warned on a scam call.")
    finally:
        proc.terminate()
        proc.wait(timeout=5)


if __name__ == "__main__":
    main()
