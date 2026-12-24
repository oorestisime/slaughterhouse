#!/usr/bin/env python3
"""Checks `slaughter update` and install.sh, with a curl that gives out local files. Needs scripts/build.sh."""
import hashlib, os, shutil, stat, subprocess, sys, tempfile
top = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
work = os.path.realpath(tempfile.mkdtemp()); srv, fake, bin = (f"{work}/{d}" for d in ("srv", "fake", "a b"))
for d in (srv, fake, bin): os.mkdir(d)
uname = os.uname(); name = "slaughter-" + ("macos-arm64" if uname.sysname == "Darwin" else "linux-x86_64" if uname.machine == "x86_64" else "linux-arm64")
env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}

def script(path, text):
    with open(path, "w") as f: f.write(text)
    os.chmod(path, 0o755)
def serve(text, sums=None):
    """What the newest release holds."""
    script(f"{srv}/{name}", text)
    with open(f"{srv}/SHA256SUMS", "w") as f: f.write(sums or f"{'0' * 64}  slaughter-other\n{hashlib.sha256(text.encode()).hexdigest()}  {name}\n")
def fresh(): shutil.copy(f"{top}/bin/slaughter", f"{bin}/slaughter")
def run(*args, code=0, want=(), kept=False, asked=None):
    open(f"{work}/log", "w").close()
    r = subprocess.run(args, capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL); out = r.stdout + r.stderr
    log = open(f"{work}/log").read(); same = open(f"{bin}/slaughter", "rb").read() == open(f"{top}/bin/slaughter", "rb").read() if os.path.exists(f"{bin}/slaughter") else None
    bad = r.returncode != code or any(w not in out for w in want) or kept and not same or asked and asked not in log or [f for f in os.listdir(bin) if f.startswith(".")]
    if bad: sys.exit(f"FAIL {args}: exit code {r.returncode}, kept {same}, {os.listdir(bin)}\n{out}\n{log}")

script(f"{fake}/curl", f"""#!/bin/sh
for a; do case "$p" in -o) o=$a ;; esac; case "$a" in https://*) u=$a ;; esac; p=$a; done
echo "$u" >> "{work}/log"; f="{srv}/${{u##*/}}"; [ -f "$f" ] || exit 22
if [ -n "$o" ]; then cat "$f" > "$o"; else cat "$f"; fi
""")
shutil.copy(f"{top}/install.sh", srv)
new, ours = "#!/bin/sh\necho slaughter 9.9.9\n", f"{bin}/slaughter"

fresh(); serve(new); run(ours, "update", want=["Installed slaughter 9.9.9 in " + ours], asked="/releases/latest/download/" + name)
run(ours, want=["9.9.9"])
fresh(); run(ours, "update", "v0.7.0", want=["Installed slaughter 9.9.9"], asked="/releases/download/v0.7.0/" + name)
fresh(); os.symlink(ours, f"{work}/link"); run(f"{work}/link", "update", want=["Installed slaughter 9.9.9 in " + ours])
# Up to date already.
fresh(); mine = hashlib.sha256(open(ours, "rb").read()).hexdigest(); serve(new, f"{mine}  {name}\n"); run(ours, "update", want=["is what you have already"], kept=True)
os.chmod(ours, 0o644); env["SLAUGHTER_BIN"] = bin; shutil.copy(f"{top}/bin/slaughter", f"{srv}/{name}")
run("sh", f"{top}/install.sh", want=["Installed slaughter"], kept=True); run(ours, "--version"); del env["SLAUGHTER_BIN"]   # It could not run, and now it can.
# Whatever goes wrong, the old one stays.
serve(new, f"{'1' * 64}  {name}\n"); run(ours, "update", code=1, want=["damaged"], kept=True)
serve(new, f"{'1' * 64}  slaughter-other\n"); run(ours, "update", code=1, want=["damaged"], kept=True)
serve("#!/bin/sh\nexit 3\n"); run(ours, "update", code=1, want=["does not run"], kept=True)
serve(new); os.remove(f"{srv}/{name}"); run(ours, "update", code=1, want=["could not download"], kept=True)
serve(new); os.remove(f"{srv}/install.sh"); run(ours, "update", code=1, want=["could not download the install script"], kept=True)
open(f"{srv}/install.sh", "w").close(); run(ours, "update", code=1, want=["could not download the install script"], kept=True)
shutil.copy(f"{top}/install.sh", srv)
if os.getuid() != 0:
    os.chmod(bin, stat.S_IRUSR | stat.S_IXUSR); run(ours, "update", code=1, want=["cannot write to " + bin], kept=True); os.chmod(bin, 0o755)
shutil.copy(ours, f"{bin}/other"); run(f"{bin}/other", "update", code=1, want=["not called slaughter"], kept=True)
# The first time.
os.remove(ours); env["SLAUGHTER_BIN"] = bin; run("sh", f"{top}/install.sh", want=["Installed slaughter 9.9.9", "not in your PATH yet"])
os.remove(ours); os.mkdir(ours); r = subprocess.run(["sh", f"{top}/install.sh"], capture_output=True, text=True, env=env); assert r.returncode == 1 and "is a directory" in r.stderr, r
shutil.rmtree(work); print("all good")
