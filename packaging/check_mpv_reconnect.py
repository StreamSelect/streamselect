"""Does the mpv we are about to package reconnect? Run by the Windows and macOS builds.

They take whatever mpv is newest that day, and mpv 0.42 silently stopped obeying the
app's reconnect options: a dropped stream just ended. FFmpeg changed the same thing
its own way weeks later. So each build plays a made-up
stream from this machine (no account, nothing leaves it) with the app's own playback
flags. The stream's server:

* refuses the first connection with a 509, as a source does while it still counts the
  last one;
* cuts the stream once, partway through.

mpv passes when it comes back both times and the picture keeps moving. Exit code 1
fails the build, so the package is not published.

    python packaging/check_mpv_reconnect.py <path to mpv>
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CLIP = (Path(__file__).with_name("reconnect_check.ts")).read_bytes()
CLIP_S = 40.0
#: Seconds of video sent ahead of real time: what mpv can still play after the cut.
LEAD_S = 2.0
CUT_AFTER_S = 5.0
#: Seconds of new playback, after the reconnect, that prove it recovered.
RECOVERED_S = 4.0
GIVE_UP_S = 75.0


class Source(ThreadingHTTPServer):
    """The made-up source: 509 first, one cut, then a steady live stream."""

    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.lock = threading.Lock()
        self.requests = 0
        self.live_from = None          # when the first accepted connection began
        self.cut_at = None
        self.back_at = None
        self.stopping = False

    def server_bind(self) -> None:
        # HTTPServer's own looks up this machine's name, which can hang for 35 s on a Mac.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class Handler(BaseHTTPRequestHandler):
    server: Source

    def do_GET(self) -> None:  # noqa: N802 (http.server's name)
        src = self.server
        with src.lock:
            src.requests += 1
            first = src.requests == 1
            if not first and src.live_from is None:
                src.live_from = time.monotonic()
            elif src.cut_at is not None and src.back_at is None:
                src.back_at = time.monotonic()
        if first:
            say("source: refused the first connection (509)")
            self.send_error(509, "Bandwidth Limit Exceeded")
            return
        say("source: accepted a connection")
        self.send_response(200)
        self.send_header("Content-Type", "video/mp2t")
        self.end_headers()
        rate = len(CLIP) / CLIP_S
        at = int((time.monotonic() - src.live_from) * rate) // 188 * 188      # live: joins where it is now
        try:
            while not src.stopping and at < len(CLIP):
                now = time.monotonic() - src.live_from
                if src.cut_at is None and now > CUT_AFTER_S:
                    src.cut_at = time.monotonic()
                    say("source: cut the stream")
                    return
                upto = min(len(CLIP), int((now + LEAD_S) * rate) // 188 * 188)
                if upto > at:
                    self.wfile.write(CLIP[at:upto])
                    at = upto
                time.sleep(0.1)
        except OSError:
            pass                       # the player left

    def log_message(self, *_args) -> None:
        pass


_START = time.monotonic()


def say(text: str) -> None:
    print(f"{time.monotonic() - _START:5.1f}s  {text}", flush=True)


def ask(addr: str, *command: object):
    """mpv's answer to one command, or None when it gave none."""
    from streamselect.core.players import mpv_ipc

    try:
        with mpv_ipc.connect(addr, timeout=2) as conn:
            conn.sendall(json.dumps({"command": command, "request_id": 7}).encode() + b"\n")
            data = b""
            while chunk := conn.recv(65536):
                data += chunk
                for line in data.split(b"\n")[:-1]:
                    reply = json.loads(line)
                    if reply.get("request_id") == 7:
                        return reply.get("data", reply.get("error"))
    except (OSError, ValueError):
        pass
    return None


def check(mpv: str) -> str | None:
    """Play the made-up stream; returns what went wrong, or None."""
    os.environ["MPV_BINARY"] = mpv
    from streamselect.core.players import mpv_ipc
    from streamselect.core.players.mpv_args import file_options, loadfile_command, stream_args

    source = Source()
    threading.Thread(target=source.serve_forever, daemon=True).start()
    addr = mpv_ipc.address(f"reconnect-check-{os.getpid()}")
    say("source: ready")
    flags = stream_args()              # asks mpv which flags it knows
    say(f"app flags: {' '.join(flags)}")
    player = subprocess.Popen(
        [mpv, "--no-config", "--vo=null", "--ao=null", "--hwdec=no", "--idle=yes", "--cache=yes",
         f"--input-ipc-server={addr}", *flags],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    last, moved = None, 0.0            # moved: seconds of polling in which the picture moved, since the reconnect
    try:
        # Started the way the app starts a live channel: into a window already open.
        while not mpv_ipc.is_ready(addr) and time.monotonic() - _START < GIVE_UP_S:
            time.sleep(0.1)
        load = loadfile_command(f"http://127.0.0.1:{source.server_port}/live/test/test/1.ts",
                                file_options(live_reconnect=True))
        say(f"live options: {load[3:]}")
        if (answer := ask(addr, *load)) is None or answer in ("invalid parameter", "error running command"):
            return f"it did not accept the app's play command ({answer})"
        while time.monotonic() - _START < GIVE_UP_S:
            time.sleep(0.5)
            if player.poll() is not None:
                return f"mpv exited by itself with code {player.returncode}"
            pos = ask(addr, "get_property", "time-pos")
            pos = pos if isinstance(pos, (int, float)) else None
            # The first LEAD_S after the cut may still be what was buffered before it.
            if source.back_at and time.monotonic() - source.back_at > LEAD_S and pos is not None and pos != last:
                moved += 0.5
            last = pos if pos is not None else last
            if moved >= RECOVERED_S:
                say("player: playing again after the cut")
                return None
        if source.live_from is None:
            return "it never tried again after the source refused the first connection"
        if source.back_at is None:
            return "it never reconnected after the stream was cut"
        return "it reconnected after the cut, but playback did not go on"
    finally:
        source.stopping = True
        player.kill()
        player.wait()
        mpv_ipc.discard(addr)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    mpv = str(Path(sys.argv[1]).resolve())
    version = subprocess.run([mpv, "--version"], capture_output=True, encoding="utf-8",
                             errors="replace", timeout=60).stdout.splitlines()
    say(version[0] if version else "mpv printed no version")
    problem = check(mpv)
    if problem:
        print(f"::error::The packaged mpv does not reconnect: {problem}. "
              "See FFMPEG_NETWORK_FLAG and LIVE_RECONNECT_OPTION in streamselect/core/players/mpv_args.py.")
        return 1
    print("The packaged mpv reconnects.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
