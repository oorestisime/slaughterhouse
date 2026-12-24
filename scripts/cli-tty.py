#!/usr/bin/env python3
"""Types into the prompt and `top` of bin/slaughter in a terminal of its own, and checks what they show.
Usage: cli-tty.py PORT. Needs the test server and scripts/build.sh."""
import codecs, fcntl, os, pty, re, select, signal, struct, sys, tempfile, termios, time
port, home = sys.argv[1], tempfile.mkdtemp()

class Term:
    def __init__(self, *args):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.environ.update(TERM="xterm-256color", HOME=home, XDG_CONFIG_HOME=home, XDG_STATE_HOME=home, XDG_DATA_HOME=home)
            time.sleep(.3)   # until the window has its size
            os.execv("bin/slaughter", ["slaughter", "--port", port, *args])
        self.size(110, 30); self.seen = ""; self.text = codecs.getincrementaldecoder("utf-8")("replace")
    def size(self, w, h): fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", h, w, 0, 0))
    def read(self, seconds):
        if not select.select([self.fd], [], [], seconds)[0]: return False
        try: data = os.read(self.fd, 65536)
        except OSError: return False   # Linux says so when the program has ended
        self.seen += re.sub(r"\x1b(\[[0-9;?<>=]*[A-Za-z]|[()][A-Z0-9]|[=>])", "", self.text.decode(data)); return bool(data)
    def key(self, keys, settle=.5):
        """Types, once nothing has moved for a moment: a key is lost if the prompt is not back yet."""
        end = time.time() + 5
        while settle and time.time() < end and self.read(settle): pass
        self.seen = ""; os.write(self.fd, keys.encode())
    def wait(self, *words, seconds=15):
        """Until every word was on the screen since the last key."""
        end = time.time() + seconds
        while not all(w in self.seen for w in words):
            if time.time() > end: sys.exit(f"FAIL: no {[w for w in words if w not in self.seen]} in:\n{self.seen[-3000:]}")
            self.read(.2)
    def ended(self):
        end = time.time() + 10
        while time.time() < end:
            self.read(.1); pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                assert status == 0, status
                return
        os.kill(self.pid, signal.SIGKILL); sys.exit(f"FAIL: it does not end:\n{self.seen[-2000:]}")

t = Term(); t.wait("ClickHouse")
t.key("SELECT number * 1111 AS n FROM numbers(4)\r"); t.wait("3333", "4 rows")
t.key("SELECT nope\r"); t.wait("nope", "code 47")
t.key("SELECT 'a\u00e9\u4e16', 6 * 7\x7f8\r"); t.wait("a\u00e9\u4e16", "48")
t.key("SELECT sleepEachRow(1) FROM numbers(60) SETTINGS max_block_size = 1\r"); t.wait("rows/s"); t.key("\x03", 0); t.wait("Stopped after", "❯")   # Ctrl-C stops the query, not the prompt
t.key("\x1b[A\x1b[A\r"); t.wait("48")   # the one before, from the history
t.size(70, 20); os.kill(t.pid, signal.SIGWINCH); t.key("SELECT 'narrow'\r"); t.wait("narrow", "1 row")
t.key("\x04"); t.ended()
t = Term("top"); t.wait("ClickHouse", "queries")
t.key("\t"); t.wait("queries/s"); t.key("\t"); t.wait("to keep an eye on")
t.size(80, 24); os.kill(t.pid, signal.SIGWINCH); t.key("\t"); t.wait("merges"); t.key("q"); t.ended()
print("all good")
