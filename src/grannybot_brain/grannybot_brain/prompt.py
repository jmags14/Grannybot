"""Playback from the MentorPi container through the host's PulseAudio socket."""
import os
import subprocess


def play_prompt(text):
    sound = subprocess.run(
        ["espeak-ng", "-s", "145", "--stdout", text],
        check=True, stdout=subprocess.PIPE, timeout=10,
    ).stdout
    env = os.environ.copy()
    socket = "/run/user/1000/pulse/native"
    if os.path.exists(socket):
        env.setdefault("PULSE_SERVER", f"unix:{socket}")
    sink = os.getenv("GRANNYBOT_AUDIO_SINK") or subprocess.check_output(
        ["pactl", "get-default-sink"], env=env, text=True, timeout=5,
    ).strip()
    if not sink or sink == "auto_null":
        raise RuntimeError("The Pi has no active speaker")
    subprocess.run(["paplay", "--device", sink], input=sound, env=env, check=True, timeout=15)
