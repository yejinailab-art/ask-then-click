"""Records the demo window itself, for the README picture and the video. Linux with X11 and ffmpeg.

    Xvfb :90 -screen 0 2160x2700x24 &
    DISPLAY=:90 PYTHONPATH=src python tools/record_demo.py out.mp4 reply:yes bait:no login:yes,yes

What you see is the program running on its pretend screen. The answers are pressed by the script.
"""

import os
import subprocess
import sys
import threading
import time

from ask_then_click.panel import show_demo


def main(out: str, *plan: str) -> int:
    scenes = [p.split(":")[0] for p in plan]
    answers = [a for p in plan for a in p.split(":")[1].split(",") if a]
    recorder = []

    def start():
        time.sleep(0.25)
        recorder.append(subprocess.Popen(
            ["ffmpeg", "-v", "error", "-y", "-f", "x11grab", "-draw_mouse", "0", "-framerate", "30", "-video_size", "2160x2700", "-i",
             os.environ["DISPLAY"], "-vf", "scale=1080:1350:flags=area", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12",
             "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE))

    threading.Thread(target=start, daemon=True).start()
    began = time.monotonic()
    code = show_demo(scenes, tall=True, scale=3.0, answers=answers, pace=0.62, hold=0.75, read_time=2.0)
    recorder[0].communicate(b"q", timeout=30)
    print(f"{time.monotonic() - began:.1f}s")
    return code


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
