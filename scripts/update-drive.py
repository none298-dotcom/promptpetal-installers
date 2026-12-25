"""Installs a published website build of Prompt Petal, presses its own "Install and restart",
and proves what is installed and running afterwards. Public downloads only."""
import glob, hashlib, io, os, subprocess, sys, time, urllib.request, zipfile, re
import xml.etree.ElementTree as ET
import pyautogui, pytesseract
from PIL import Image, ImageGrab, ImageOps

WIN = sys.platform == "win32"
OLD_V, OLD_B = os.environ.get("OLD_VERSION", "1.6.3"), os.environ.get("OLD_BUILD", "60")
NEW_V, NEW_B = os.environ.get("NEW_VERSION", "1.6.4"), os.environ.get("NEW_BUILD", "62")
OUT = os.path.abspath("proof"); os.makedirs(OUT, exist_ok=True)
pyautogui.FAILSAFE = False
if WIN:
    pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

if WIN:
    # A copy opened from Explorer gets the machine's own module path, not the one pwsh 7 hands to this job.
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment") as k:
        os.environ["PSModulePath"] = os.path.expandvars(winreg.QueryValueEx(k, "PSModulePath")[0])

def log(*a):
    line = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    print(line, flush=True)
    with open(os.path.join(OUT, "log.txt"), "a", encoding="utf-8") as f: f.write(line + "\n")

def fail(msg):
    shot("99-failure"); log("FAILED:", msg); log(procs_text()); sys.exit(1)

def shot(name):
    img = (pyautogui.screenshot() if WIN else ImageGrab.grab()).convert("RGB")
    img.save(os.path.join(OUT, name + ".png"))
    return img

def ps(cmd):
    return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True).stdout.strip()

def procs():
    """pid -> command line of every running Prompt Petal."""
    if WIN:
        out = ps("Get-CimInstance Win32_Process -Filter \"Name='Prompt Petal.exe'\" | % { \"$($_.ProcessId)|$($_.ExecutablePath)\" }")
        return {int(l.split("|")[0]): l.split("|", 1)[1] for l in out.splitlines() if "|" in l}
    found = {}
    for d in glob.glob("/proc/[0-9]*"):
        try: exe = os.readlink(d + "/exe")
        except OSError: continue
        if "Prompt" in exe: found[int(d[6:])] = exe
    return found

def procs_text():
    return "processes: " + repr(procs())

def download(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": "ci-update-test"})
    with urllib.request.urlopen(req, timeout=600) as r, open(path, "wb") as f:
        while chunk := r.read(1 << 20): f.write(chunk)
    log("downloaded", url, os.path.getsize(path), "bytes, sha256", sha(path))

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20): h.update(chunk)
    return h.hexdigest()

def props(app_dir):
    """distribution.properties out of the jar in a jpackage app folder."""
    for jar in glob.glob(os.path.join(app_dir, "*.jar")):
        with zipfile.ZipFile(jar) as z:
            if "distribution.properties" in z.namelist():
                text = z.read("distribution.properties").decode()
                return dict(l.split("=", 1) for l in text.splitlines() if "=" in l and not l.startswith("#"))
    return {}

def words(img):
    """Every word on screen with its centre, read plain and inverted (white text on a button)."""
    found = []
    big = ImageOps.grayscale(img).resize((img.width * 2, img.height * 2), Image.LANCZOS)
    for variant in (big, ImageOps.invert(big)):
        d = pytesseract.image_to_data(variant, output_type=pytesseract.Output.DICT, config="--psm 11")
        for i, t in enumerate(d["text"]):
            if t.strip():
                found.append((t.strip(), (d["left"][i] + d["width"][i] / 2) / 2, (d["top"][i] + d["height"][i] / 2) / 2))
    return found

def filled_buttons(img):
    """Boxes of the accent colour, found on a quarter size copy."""
    small = img.resize((img.width // 4, img.height // 4), Image.NEAREST)
    left = {(x, y) for y in range(small.height) for x in range(small.width)
            if (lambda c: c[0] > 180 and 80 < c[1] < 150 and c[2] < 80)(small.getpixel((x, y)))}
    while left:
        stack = [left.pop()]; xs, ys = [], []
        while stack:
            x, y = stack.pop(); xs.append(x); ys.append(y)
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if n in left: left.remove(n); stack.append(n)
        yield (min(xs) * 4, min(ys) * 4, max(xs) * 4 + 4, max(ys) * 4 + 4)

def find_button(img):
    # First each filled button read on its own: the words on it are white on the accent colour.
    for box in filled_buttons(img):
        w_, h_ = box[2] - box[0], box[3] - box[1]
        if not (90 < w_ < 320 and 24 < h_ < 70): continue
        crop = ImageOps.invert(ImageOps.grayscale(img.crop(box))).resize((w_ * 3, h_ * 3), Image.LANCZOS)
        text = pytesseract.image_to_string(crop, config="--psm 7").lower()
        if "restart" in text: return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    w = words(img)
    for t, x, y in w:
        if t.lower() == "restart" and any(o.lower() == "install" and abs(oy - y) < 10 and 0 < x - ox < 140 for o, ox, oy in w):
            return x - 25, y
    # The banner's sentence read but not the button's words: take the filled button on the same row.
    for t, x, y in w:
        if t.lower().startswith("ready") and any(o.lower() == "version" and abs(oy - y) < 10 for o, ox, oy in w):
            row = int(y)
            xs = [px for px in range(int(x) + 40, img.width) if (lambda c: max(c) - min(c) > 80)(img.getpixel((px, row - 9)))]
            if xs: return (xs[0] + min(xs[-1], xs[0] + 140)) / 2, row
    return None

feed = urllib.request.urlopen(urllib.request.Request("https://promptpetal.com/appcast.xml",
        headers={"User-Agent": "ci-update-test"}), timeout=60).read()
open(os.path.join(OUT, "appcast.xml"), "wb").write(feed)
NS = "{http://www.andymatuschak.org/xml-namespaces/sparkle}"
os_name = "windows" if WIN else "linux"
offered = [(i.findtext(NS + "version"), i.find("enclosure").get(NS + "sha256")) for i in ET.fromstring(feed).iter("item")
           if i.find("enclosure").get(NS + "os") == os_name]
log("live feed offers", os_name, offered)
if not offered or offered[0][0] != NEW_B: fail("the live feed does not offer build " + NEW_B)
new_sha = offered[0][1]

env = dict(os.environ, PROMPTPETAL_HOME=os.path.abspath("pp-home"))  # scratch data, no first run tour, counted as debug
os.makedirs(env["PROMPTPETAL_HOME"], exist_ok=True)
os.makedirs("dl", exist_ok=True)

if WIN:
    old = os.path.abspath(f"dl/Prompt-Petal-{OLD_V}-{OLD_B}.exe")
    download(f"https://promptpetal.com/downloads/{os.path.basename(old)}", old)
    def signature(path):
        return ps(f"$s=Get-AuthenticodeSignature '{path}'; \"$($s.Status) $($s.SignerCertificate.Subject)\"")
    log("old installer signature:", signature(old))
    published = os.path.abspath(f"dl/Prompt-Petal-{NEW_V}-{NEW_B}.exe")
    download(f"https://promptpetal.com/downloads/{os.path.basename(published)}", published)
    log("published new installer signature:", signature(published))
    code = subprocess.run([old, "/quiet"]).returncode
    log("old installer exit code", code)
    if code not in (0, 3010): fail("old version did not install")
    def registry():
        return ps("Get-ItemProperty 'HKCU:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*','HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*' -EA SilentlyContinue | ? DisplayName -like '*Prompt Petal*' | % { \"$($_.DisplayName) $($_.DisplayVersion)\" }")
    exe = next(iter(glob.glob(os.path.join(os.environ["LOCALAPPDATA"], "Prompt Petal", "Prompt Petal.exe"))
                    + glob.glob(r"C:\Program Files\Prompt Petal\Prompt Petal.exe")), None)
    if not exe: fail("installed exe not found")
    app_dir = os.path.join(os.path.dirname(exe), "app")
    def installed():
        return f"registry [{registry()}] {props(app_dir)} at {exe}"
else:
    exe = os.path.abspath("Applications/Prompt-Petal.AppImage"); os.makedirs("Applications", exist_ok=True)
    download(f"https://promptpetal.com/downloads/Prompt-Petal-{OLD_V}-{OLD_B}-x86_64.AppImage", exe)
    os.chmod(exe, 0o755)
    def appimage_props():
        d = f"extract-{time.time_ns()}"; os.makedirs(d)
        subprocess.run([exe, "--appimage-extract"], cwd=d, stdout=subprocess.DEVNULL, check=True)
        for root, _, files in os.walk(d):
            if any(f.endswith(".jar") for f in files):
                p = props(root)
                if p: return p
        return {}
    def installed():
        return f"{appimage_props()} sha256={sha(exe)} at {exe}"

before = installed()
log("BEFORE:", before)
if f"'build': '{OLD_B}'" not in before: fail("the old build installed is not " + OLD_B)

applog = open(os.path.join(OUT, "app-output.txt"), "w")
subprocess.Popen([exe], env=env, stdout=applog, stderr=subprocess.STDOUT, start_new_session=True)
button = None
for n in range(30):
    time.sleep(5)
    img = shot("01-old-offers-update")
    button = find_button(img)
    if button: break
    log("no update banner yet", n)
if not button: fail("the old build never showed Install and restart")
old_pids = set(procs())
TRACE_FILE = "/tmp/handover-trace.txt"
def jpackage_env(pids):
    """The jpackage launcher's own variables in each running copy's environment."""
    if WIN: return {}
    found = {}
    for p in pids:
        try: env_ = open(f"/proc/{p}/environ", "rb").read().split(b"\0")
        except OSError: continue
        found[p] = [e.decode(errors="replace") for e in env_ if b"JPACKAGE" in e]
    return found
old_env = jpackage_env(old_pids)
log("jpackage variables in the old copy:", old_env)
log("old copy running:", procs())
if not old_pids: fail("old copy not running")
pyautogui.moveTo(*button); time.sleep(0.5); shot("02-about-to-press")
if not WIN and os.environ.get("TRACE") == "true":
    # What the old copy starts when it hands over, and what the new one says before it ends.
    subprocess.Popen(["sudo", "strace", "-f", "-v", "-tt", "-s", "300", "-e", "trace=execve,exit_group,write", "-o",
                      TRACE_FILE] + [a for p in old_pids for a in ("-p", str(p))])
    time.sleep(3)
pyautogui.click()
log("pressed Install and restart at", button)

new = {}
for n in range(150):
    time.sleep(2)
    if n < 15: shot(f"03-progress-{n:02d}")
    now = procs()
    if now and not (set(now) & old_pids):
        new = now; break
    if not WIN and n == 30:
        listing = subprocess.run(["ps", "-eo", "pid,ppid,pgid,stat,args"], capture_output=True, text=True).stdout
        log("handover processes:\n" + "\n".join(l[:200] for l in listing.splitlines() if any(k in l for k in ("Prompt", "update", "sleep", ".mount_"))))
    if n % 10 == 9:
        shot("03-progress-late"); log("waiting", now)
carried = {}
if not WIN and os.path.exists(TRACE_FILE):
    subprocess.run(["sudo", "pkill", "strace"]); time.sleep(2)
    # Only the launcher's own variables are read out of it.
    for line in open(TRACE_FILE, errors="replace"):
        if "execve(" in line and exe in line and "_JPACKAGE" in line:
            carried = dict(re.findall(r'"(_JPACKAGE[A-Z_]*)=([^"]*)"', line)); break
    log("jpackage variables handed to the new copy:", carried)
    log("new copy printed the java usage text:", any("Usage: java" in l for l in open(TRACE_FILE, errors="replace")))
if not new and not WIN:
    log("after the press, the file on disk:", sha(exe), "beside it:", os.listdir(os.path.dirname(exe)))
def starts(extra, name):
    """Opens the installed file and says whether it is still up after 30 seconds."""
    for p in procs(): subprocess.run(["kill", str(p)], capture_output=True)
    time.sleep(3)
    out = open(os.path.join(OUT, name + ".txt"), "w")
    child = subprocess.Popen([exe], env=dict(env, **extra), stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    time.sleep(30)
    shot(name)
    up = child.poll() is None and bool(procs())
    said = open(os.path.join(OUT, name + ".txt")).read()
    log(name, "extra env", extra, "-> running" if up else f"-> exited {child.poll()}",
        "| printed the java usage text" if "Usage: java" in said else "", "| jpackage variables:", jpackage_env(procs()))
    return up

if not new and not WIN:
    log("installed file now:", installed())
    starts({}, "06-opened-by-hand")
    starts(carried, "07-opened-with-the-old-copys-variable")
    for p in procs(): subprocess.run(["kill", "-9", str(p)], capture_output=True)
    time.sleep(8)
    starts({}, "08-opened-by-hand-again")
    # The new build's own updater starts its successor with the environment of a child process.
    # The app runs xprop every second or two, so read that child's environment, in memory only.
    child_trace = "/tmp/child-trace.txt"
    subprocess.run(["sudo", "timeout", "20", "strace", "-f", "-v", "-s", "4000", "-e", "trace=execve", "-o", child_trace]
                   + [a for p_ in procs() for a in ("-p", str(p_))], capture_output=True)
    subprocess.run(["sudo", "chmod", "644", child_trace])
    passed = None
    for line in open(child_trace, errors="replace"):
        if 'execve("' in line and '["xprop"' in line and "_JPACKAGE" in line:
            passed = dict(e.split("=", 1) for e in re.findall(r'"([A-Za-z_][A-Za-z0-9_]*=[^"]*)"', line)); break
    subprocess.run(["sudo", "rm", "-f", child_trace])
    if passed is None:
        log("no child of the new build was seen with a launcher variable")
    else:
        log(NEW_V, "hands its children:", {k: v for k, v in passed.items() if k.startswith("_JPACKAGE") or k == "LD_LIBRARY_PATH"})
        def launch(name, environment):
            for p_ in procs(): subprocess.run(["kill", "-9", str(p_)], capture_output=True)
            time.sleep(8)
            out = os.path.join(OUT, name + ".txt")
            child = subprocess.Popen([exe], env=environment, stdout=open(out, "w"), stderr=subprocess.STDOUT, start_new_session=True)
            time.sleep(30)
            shot(name)
            log(name, "-> running" if child.poll() is None and procs() else f"-> exited {child.poll()}",
                "| printed the java usage text" if "Usage: java" in open(out).read() else "")
        launch("09-started-as-the-new-build-would", passed)
        launch("10-same-without-the-launcher-variable", {k: v for k, v in passed.items() if not k.startswith("_JPACKAGE")})
if not new: fail("the old copy was not replaced by a new running one within 5 minutes")
log("new copy running:", new)
time.sleep(30)
shot("04-new-running")
if not (set(procs()) & set(new)): fail("the new copy did not stay up")
after = installed()
log("AFTER:", after)
if f"'build': '{NEW_B}'" not in after or f"'version': '{NEW_V}'" not in after: fail("installed build is not " + NEW_B)
if not WIN and sha(exe) != new_sha: fail("AppImage bytes differ from the feed")
if WIN:
    log("installed exe signature:", ps(f"$s=Get-AuthenticodeSignature '{exe}'; \"$($s.Status) $($s.SignerCertificate.Subject)\""))

# Close and open it again: the installed copy shows its window, with no update left to offer.
for pid in procs():
    subprocess.run(["taskkill", "/F", "/PID", str(pid)] if WIN else ["kill", str(pid)], capture_output=True)
time.sleep(5)
for _ in range(30):
    if not procs(): break
    time.sleep(1)
log("still running after close:", procs())
again = open(os.path.join(OUT, "05-reopened.txt"), "w")
child = subprocess.Popen([exe], env=env, stdout=again, stderr=subprocess.STDOUT, start_new_session=True)
time.sleep(30)
img = shot("05-reopened")
said = open(os.path.join(OUT, "05-reopened.txt")).read()
log("reopened: exit", child.poll(), "processes", procs(), "| output:", [l for l in said.splitlines() if l.strip() and not any(x in l for x in ("SKIKO", "skiko", "dbind", "	at "))][:8])
if not procs(): fail("installed copy did not reopen")
if find_button(img): fail("the new build still offers an update")
log("PASS")
