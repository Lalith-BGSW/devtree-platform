"""Hosting safeguards: daily AI call cap and optional frontend serving; both off by default."""
import os, sys, tempfile, importlib
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ["PINMUX_NO_DOTENV"] = "1"
FAILS = []
def check(n, ok, i=""):
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" -> {i}"))
    if not ok: FAILS.append(n)

from app import llm_client as L
os.environ.pop("LLM_DAILY_CALL_CAP", None)
for _ in range(3): L._daily_cap_check()
check("no cap by default", True)
os.environ["LLM_DAILY_CALL_CAP"] = "2"
L._daily.update(day="", calls=0)
L._daily_cap_check(); L._daily_cap_check()
try:
    L._daily_cap_check(); hit = False
except L.LLMError as e:
    hit = "daily AI call limit" in str(e)
check("cap blocks the 3rd call", hit)
L._daily.update(day="2000-01-01", calls=99)
try:
    L._daily_cap_check(); new_day = True
except L.LLMError:
    new_day = False
check("cap resets on a new day", new_day)
os.environ.pop("LLM_DAILY_CALL_CAP")

from fastapi.testclient import TestClient
from app import main
c = TestClient(main.app)
check("API route still answers with no frontend dir", c.get("/api/spi-tool/families").status_code == 200)
d = tempfile.mkdtemp(); open(os.path.join(d, "index.html"), "w").write("<html>devtree</html>")
os.environ["DEVTREE_FRONTEND_DIR"] = d
os.environ["DEVTREE_CORS_ORIGINS"] = "https://a.example, https://b.example"
main2 = importlib.reload(main)
c2 = TestClient(main2.app)
check("frontend served at /", "devtree" in c2.get("/").text)
check("API still wins over static files", c2.get("/api/spi-tool/families").status_code == 200)
print("FAILED: " + ", ".join(FAILS) if FAILS else "all hosting checks passed")
sys.exit(1 if FAILS else 0)
