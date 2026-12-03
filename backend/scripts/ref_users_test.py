"""Several people at once: each browser session has its own documents, idle sessions expire, AI runs are capped, and a slow AI run does not stall others."""
import os, sys, time, threading, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from types import SimpleNamespace
from fastapi.testclient import TestClient
from app.main import app
from app import ref_flow as F, llm_client

def check(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name, "" if ok else extra)
    if not ok:
        sys.exit(1)

DOC = (" Primary USB Controller Interrupts\n pwr_event_irq   130   power\n irq   133   main\n\nNote: The listed interrupt numbers do not include the offset (offset of 32).\n").encode()
A, B = "aaaaaaaa-1111-2222", "bbbbbbbb-3333-4444"
c = TestClient(app)
def up(sid, data=DOC, name="d.txt"):
    return c.post("/api/ref/ingest", data={"component": "USB"}, files=[("files", (name, data, "text/plain"))], headers={"X-Session": sid})
def call(path, sid, **body):
    return c.post(path, json=body, headers={"X-Session": sid})

# ---- isolation
ra, rb = up(A), up(B)
did = ra.json()["docs"][0]["doc_id"]
check("two people uploading the same file each get their own copy", rb.status_code == 200 and rb.json()["docs"][0]["doc_id"] == did)
check("a document id from one session does not work in another", call("/api/ref/read", "cccccccc-5555-6666", component="USB", doc_ids=[did], ai=False).status_code == 409)
check("a call with no session header cannot read a session's documents", c.post("/api/ref/read", json={"component": "USB", "doc_ids": [did], "ai": False}).status_code == 409)
call("/api/ref/forget", A, doc_ids=[did])
check("removing a document in one session leaves the other's alone", call("/api/ref/read", A, component="USB", doc_ids=[did], ai=False).status_code == 409
      and call("/api/ref/read", B, component="USB", doc_ids=[did], ai=False).status_code == 200)
# ---- limits are per session
for i in range(F.MAX_DOCS):
    assert up(A, DOC + str(i).encode(), f"f{i}.txt").status_code == 200
check("the document limit is per session, not shared", up(A, DOC + b"x", "over.txt").status_code == 400 and up(B, DOC + b"y", "other.txt").status_code == 200)
# ---- idle sessions expire
F.STORE[B]["seen"] -= F.SESSION_TTL + 5
check("a session idle for hours is dropped", call("/api/ref/read", B, component="USB", doc_ids=[did], ai=False).status_code == 409)
check("a bad session id is treated as no session", F._clean_sid("../../etc") == F.DEFAULT_SID)
# ---- session count is capped
for i in range(F.MAX_SESSIONS + 5):
    F._space(f"load{i:04d}-aaaa", create=True)
check("the number of sessions is capped", len(F.STORE) <= F.MAX_SESSIONS)

# ---- a slow AI run does not stall others, and AI runs are capped
class Slow:
    def __init__(self): self.n = 0
    def create(self, **kw):
        time.sleep(1.2)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({"facts": []})))], usage={})
llm_client.get_client = lambda f: SimpleNamespace(chat=SimpleNamespace(completions=Slow()))
S1, S2 = "dddddddd-7777-8888", "eeeeeeee-9999-0000"
d1 = up(S1).json()["docs"][0]["doc_id"]; d2 = up(S2).json()["docs"][0]["doc_id"]
out = {}
def slow(): out["t"] = call("/api/ref/ai-test", S1, component="USB", doc_ids=[d1]).status_code
th = threading.Thread(target=slow); th.start(); time.sleep(0.3)
t0 = time.time(); r = call("/api/ref/search", S2, doc_ids=[d2], query="main interrupt", k=2); dt = time.time() - t0
check("another person's request is answered while an AI run is in progress", r.status_code == 200 and dt < 0.8, f"{dt:.2f}s")
th.join()
F.AI_WAIT = 0.2
for _ in range(3):
    F._AI.acquire()
r = call("/api/ref/read", S1, component="USB", doc_ids=[d1], ai=True)
check("when all AI slots are taken the person is told to try again", r.status_code == 429 and "try again" in r.json()["detail"].lower(), r.text)
check("reading without AI is not held up by AI runs", call("/api/ref/read", S1, component="USB", doc_ids=[d1], ai=False).status_code == 200)
for _ in range(3):
    F._AI.release()
print("ref_users tests: all passed")
