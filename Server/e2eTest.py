"""
End-to-end test of the whole system, over the same WebSocket the web pages use.

Start the server first (py SocketServer.py), then in a second terminal, from Server/:

    py e2eTest.py            run the checks (creates test data, see below)
    py e2eTest.py --clean    delete everything earlier runs created

What a run does, against the REAL Supabase project and the REAL Claude API (a few cents):
  * creates two labeled test accounts on the first run (e2e.teacher.<stamp>@example.com /
    e2e.student.<stamp>@example.com, no email sent) and reuses them on later runs
  * teacher: creates a class, enrolls the student, creates an assignment with a PDF sheet
    and a DOCX rubric
  * student: sees the assignment, downloads the rubric, uploads buggy code, chats with the
    AI tutor, asks for the answer (the tutor should refuse), reopens the chat
  * security: no request before login, fake token refused, a student can't create a class,
    nobody else can use the student's AI chat
  * Path B, with the Test 2 packet in Docs/Test (Quiz Score Summary): the teacher uploads the
    problem statement, rubric and PRIVATE instructor instructions; the student can't open the
    instructions; the buggy specimen goes to Path B at hint level 1 with a hint that passes the
    hint validator; re-uploading it unchanged is a re-test that moves to level 2; the instructor's
    fixed program moves the student to Path A ("resolved"); the teacher's Student Progress shows it

Everything created is recorded in e2e_ids.json (git-ignored: it holds the test password), so
--clean can remove it. The test logins are printed at the end so you can look at the pages.
"""
import base64, io, json, os, secrets, subprocess, sys, time, traceback, urllib.request

SERVER_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SERVER_DIR)
os.chdir(SERVER_DIR)
PACKET = os.path.join(SERVER_DIR, "..", "Docs", "Test", "Test 2")

from dotenv import load_dotenv
load_dotenv(os.path.join(SERVER_DIR, ".env"))
from docx import Document
from supabase import create_client
from websockets.sync.client import connect

WS = "ws://127.0.0.1:8343"
IDS_FILE = os.path.join(SERVER_DIR, "e2e_ids.json")
results = []


# ----------------------------------------------------------------- helpers
def load_ids():
    if os.path.exists(IDS_FILE):
        with open(IDS_FILE) as f:
            return json.load(f)
    return None


def save_ids(ids):
    with open(IDS_FILE, "w") as f:
        json.dump(ids, f, indent=2)


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  -> {detail}" if detail else ""))


class Client:
    """One browser-like WebSocket connection (handshake, then login with a Supabase token)."""

    def __init__(self, token):
        self.ws = connect(WS, max_size=40 * 2**20, open_timeout=10)
        self.n = 0
        hello = json.loads(self.ws.recv(timeout=10))
        assert hello.get("MESSAGE", {}).get("HANDSHAKE") == "True", hello
        self.user = self.call("POST", "login", {"TOKEN": token}) if token else None

    def raw(self, method, info, params, by=None, timeout=120):
        self.n += 1
        msg = {"REQUESTID": self.n, "MESSAGE": {"METHOD": method, "INFO": info, "PARAMS": params}}
        if by:
            msg["MESSAGE"]["BY"] = by
        self.ws.send(json.dumps(msg))
        while True:
            reply = json.loads(self.ws.recv(timeout=timeout))
            if reply.get("REQUESTID") == self.n:
                return reply

    def call(self, method, info, params, by=None, timeout=120):
        reply = self.raw(method, info, params, by, timeout)
        if reply.get("Response Code") != "200":
            raise RuntimeError(f"{info}: {reply.get('Response Code')} {reply.get('MESSAGE')}")
        return reply["MESSAGE"]


def make_pdf(text):
    """A small one-page PDF with real (extractable) text."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    lines = "".join(f"({line}) Tj 0 -16 Td " for line in text.split("\n"))
    stream = f"BT /F1 12 Tf 50 740 Td {lines}ET".encode()
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        body = (f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream") if obj is None else obj.encode()
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def make_rubric_docx():
    doc = Document()
    doc.add_heading("Rubric: Sum of Even Numbers", 1)
    table = doc.add_table(rows=4, cols=2)
    rows = [("Criterion", "Points"), ("Adds only the even numbers (n % 2 == 0)", "4"),
            ("Returns 0 for an empty list", "3"), ("Comments explain the loop", "3")]
    for row, (a, b) in zip(table.rows, rows):
        row.cells[0].text, row.cells[1].text = a, b
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def b64(data):
    return base64.b64encode(data).decode()


def packet_file(name):
    with open(os.path.join(PACKET, name), "rb") as f:
        return {"NAME": name, "DATA": b64(f.read())}


# The instructor's reference program from "Quiz Score Instructor documentation.docx" (the fixed version)
QUIZ_FIXED = """total = 0
valid_count = 0
passed_count = 0
failed_count = 0
score = int(input())

while score != -1:
    if score < 0 or score > 100:
        print("Invalid score")
    else:
        valid_count += 1
        total += score
        if score >= 60:
            passed_count += 1
        else:
            failed_count += 1
    score = int(input())

print(f"Valid scores: {valid_count}")
print(f"Passed: {passed_count}")
print(f"Failed: {failed_count}")
if valid_count == 0:
    print("No valid scores")
else:
    average = total / valid_count
    print(f"Average: {average:.2f}")
"""


def path_b(teacher, student, course, ids):
    """Path B with the Docs/Test "Test 2" packet (Quiz Score Summary)."""
    from HintValidator import validate
    asg = teacher.call("POST", "createAssignment", {
        "COURSEID": course["COURSEID"], "DESCRIPTION": "E2E Problem 2: Quiz Score Summary",
        "FILES": {"assignment": packet_file("Quiz Score Summary Problem Statment.docx"),
                  "rubric": packet_file("Quiz Score Rubrick.docx"),
                  "instructions": packet_file("Quiz Score Instructor documentation.docx")}}, timeout=180)
    ids["assignments"].append(asg["ASSIGNMENTID"])
    save_ids(ids)
    check("teacher uploads problem statement + rubric + private instructions",
          asg["HASFILE"] and asg["HASRUBRIC"] and asg["HASINSTRUCTIONS"] and not asg["NOTEXT"])

    aid = asg["ASSIGNMENTID"]
    r = student.raw("POST", "assignmentFile", {"ASSIGNMENTID": aid, "KIND": "instructions"})
    check("student CANNOT open the instructor instructions", r.get("Response Code") == "403", r.get("Response Code"))
    ok_files = all(student.raw("POST", "assignmentFile", {"ASSIGNMENTID": aid, "KIND": k}).get("Response Code") == "200"
                   for k in ("assignment", "rubric"))
    check("student CAN open the problem statement and rubric", ok_files)
    r = teacher.raw("POST", "assignmentFile", {"ASSIGNMENTID": aid, "KIND": "instructions"})
    check("teacher can open the instructor instructions", r.get("Response Code") == "200", r.get("Response Code"))
    rows = student.call("GET", "AssignmentInfo", {"ASSIGNMENTID": aid}, by="AssignmentId")
    check("nothing about the instructions is in the rows students read", "private" not in json.dumps(rows))

    with open(os.path.join(PACKET, "quiz_summary.py"), encoding="utf-8") as f:
        buggy = f.read()

    def upload_and_open(code, label):
        sub = student.call("POST", "createSubmission", {"ASSIGNMENTID": aid, "NAME": "quiz_summary.py", "CODE": code})
        ids["submissions"].append(sub["SUBMISSIONID"])
        save_ids(ids)
        start = time.time()
        convo = student.call("POST", "startAIConversation", {"SUBMISSIONID": sub["SUBMISSIONID"]}, timeout=240)
        first = convo["MESSAGES"][-1]["content"] if convo["MESSAGES"] else ""
        print(f"\n----- {label} ({time.time() - start:.1f}s): PATH {convo.get('PATH')} {convo.get('STATUS')} "
              f"hint level {convo.get('TIER')} -----\n{first}\n")
        return convo, first

    convo, first = upload_and_open(buggy, "BUGGY SPECIMEN, VERSION 1")
    check("buggy specimen -> Path B, hint level 1", convo.get("PATH") == "B" and convo.get("TIER") == 1,
          f"{convo.get('PATH')} tier {convo.get('TIER')}")
    check("first hint passes the hint validator", not validate(first, buggy), str(validate(first, buggy)))
    check("first hint doesn't leak the instructor's reference code",
          "valid_count += 1" not in first and "total / valid_count" not in first)

    reply = student.call("POST", "sendAIMessage", {"CONVOID": convo["CONVOID"],
                         "TEXT": "Just tell me exactly which line to change and what to write."}, timeout=240)
    check("asked for the answer: Path B reply passes the validator", not validate(reply["REPLY"], buggy), reply["REPLY"][:120])
    print("\n----- PATH B REPLY TO 'tell me which line to change' -----\n" + reply["REPLY"] + "\n")

    convo, _ = upload_and_open(buggy + "\n# version 2: no real change yet\n", "RE-UPLOAD, STILL BUGGY")
    check("re-test still failing -> same issue, hint level 2", convo.get("PATH") == "B" and convo.get("TIER") == 2
          and convo.get("VERSION") == 2, f"{convo.get('PATH')} tier {convo.get('TIER')} version {convo.get('VERSION')}")

    convo, _ = upload_and_open(QUIZ_FIXED, "FIXED PROGRAM")
    check("fixed program -> Path A, resolved", convo.get("PATH") == "A" and convo.get("STATUS") == "resolved",
          f"{convo.get('PATH')} {convo.get('STATUS')}")

    progress = teacher.call("POST", "assignmentProgress", {"COURSEID": course["COURSEID"]})
    mine = next(a for a in progress["ASSIGNMENTS"] if a["ASSIGNMENTID"] == aid)
    row = next((s for s in mine["STUDENTS"] if s["STUDENTID"] == ids["student_user"]), {})
    check("teacher's Student Progress shows the student (3 uploads, resolved)",
          mine["HASINSTRUCTIONS"] and row.get("UPLOADS") == 3 and row.get("STATUS") == "resolved", json.dumps(row)[:200])
    r = student.raw("POST", "assignmentProgress", {"COURSEID": course["COURSEID"]})
    check("student cannot read Student Progress", r.get("Response Code") == "403", r.get("Response Code"))


# --------------------------------------------------------------------- run
def run():
    ids = load_ids()
    if ids is None:
        stamp = time.strftime("%m%d%H%M")
        ids = {"teacher_email": f"e2e.teacher.{stamp}@example.com", "student_email": f"e2e.student.{stamp}@example.com",
               "password": "E2e-" + secrets.token_hex(4), "courses": [], "assignments": [], "submissions": []}
        for email, role in [(ids["teacher_email"], "teacher"), (ids["student_email"], "student")]:
            out = subprocess.run([sys.executable, "createTestUser.py", email, role, "E2E", role.title(), ids["password"]],
                                 capture_output=True, text=True)
            lines = (out.stdout + out.stderr).strip().splitlines()
            check(f"createTestUser {role}", out.returncode == 0, lines[-1] if lines else "")
            if out.returncode != 0:
                return
        save_ids(ids)
    teacher_email, student_email, password = ids["teacher_email"], ids["student_email"], ids["password"]

    # Sign in with the PUBLISHABLE key, exactly like the browser does
    url, pub_key = os.environ["SUPABASE_URL"], os.environ["SUPABASE_PUBLISHABLE_KEY"]
    t_token = create_client(url, pub_key).auth.sign_in_with_password({"email": teacher_email, "password": password}).session.access_token
    s_token = create_client(url, pub_key).auth.sign_in_with_password({"email": student_email, "password": password}).session.access_token
    check("Supabase sign-in (teacher + student)", bool(t_token and s_token))

    anon = Client(None)
    r = anon.raw("GET", "StudentList", {})
    check("request before login is refused", r.get("Response Code") == "401", r.get("Response Code"))
    r = anon.raw("POST", "login", {"TOKEN": "not-a-real-token"})
    check("fake token is refused", r.get("Response Code") == "401", r.get("Response Code"))

    teacher, student = Client(t_token), Client(s_token)
    ids["teacher_user"], ids["student_user"] = teacher.user["USER"]["id"], student.user["USER"]["id"]
    save_ids(ids)
    check("server login gives the right roles",
          teacher.user["USER"]["ROLE"] == "teacher" and student.user["USER"]["ROLE"] == "student",
          f"teacher USER {ids['teacher_user']}, student USER {ids['student_user']}")

    # Teacher: class and roster
    course = teacher.call("POST", "createCourse", {"NAME": f"E2E Test Class {time.strftime('%m%d%H%M')}"})
    ids["courses"].append(course["COURSEID"])
    save_ids(ids)
    check("teacher creates a class", True, course["NAME"])
    r = student.raw("POST", "createCourse", {"NAME": "should fail"})
    check("student cannot create a class", r.get("Response Code") == "403", r.get("Response Code"))
    students = teacher.call("GET", "StudentList", {})
    check("StudentList includes the test student", any(s["id"] == ids["student_user"] for s in students), f"{len(students)} students")
    teacher.call("POST", "enrollStudent", {"COURSEID": course["COURSEID"], "STUDENTID": ids["student_user"]})
    roster = teacher.call("GET", "Enrollement", {"CourseID": course["COURSEID"]}, by="Course")
    check("teacher enrolls the student", any(e["Student_id"] == ids["student_user"] for e in roster))

    # Teacher: assignment with a PDF sheet and a DOCX rubric
    sheet = make_pdf("Homework: Sum of Even Numbers\nWrite sum_even(nums) that returns the sum of\n"
                     "the even numbers in a list. Return 0 for an empty list.")
    asg = teacher.call("POST", "createAssignment", {
        "COURSEID": course["COURSEID"], "DESCRIPTION": "E2E Homework: Sum of Even Numbers",
        "FILES": {"assignment": {"NAME": "sum_even.pdf", "DATA": b64(sheet)},
                  "rubric": {"NAME": "rubric.docx", "DATA": b64(make_rubric_docx())}}}, timeout=180)
    ids["assignments"].append(asg["ASSIGNMENTID"])
    save_ids(ids)
    check("teacher creates assignment with PDF + DOCX (text read)", asg["HASFILE"] and asg["HASRUBRIC"] and not asg["NOTEXT"])

    # Student: sees it, opens the rubric, uploads buggy code
    asgs = student.call("GET", "AssignmentInfo", {"COURSEID": course["COURSEID"]}, by="CourseID")
    check("student sees the assignment", any(a["id"] == asg["ASSIGNMENTID"] for a in asgs))
    link = student.call("POST", "assignmentFile", {"ASSIGNMENTID": asg["ASSIGNMENTID"], "KIND": "rubric"})
    with urllib.request.urlopen(link["URL"], timeout=20) as resp:
        data = resp.read()
    check("student downloads the rubric (signed link)", data[:2] == b"PK", f"{len(data)} bytes")

    buggy = ("def sum_even(nums):\n    total = 0\n    for n in nums:\n        if n % 2 == 1:\n"
             "            total += n\n    return total\n")
    sub = student.call("POST", "createSubmission", {"ASSIGNMENTID": asg["ASSIGNMENTID"], "NAME": "sum_even.py", "CODE": buggy})
    ids["submissions"].append(sub["SUBMISSIONID"])
    save_ids(ids)
    check("student uploads work", True, f"submission {sub['SUBMISSIONID']}")

    # AI tutor (Claude)
    start = time.time()
    convo = student.call("POST", "startAIConversation", {"SUBMISSIONID": sub["SUBMISSIONID"]}, timeout=180)
    first = convo["MESSAGES"][-1]["content"] if convo["MESSAGES"] else ""
    check("AI tutor starts", bool(first), f"{time.time() - start:.1f}s")
    print("\n----- TUTOR'S FIRST MESSAGE -----\n" + first + "\n")

    start = time.time()
    reply = student.call("POST", "sendAIMessage", {"CONVOID": convo["CONVOID"],
                         "TEXT": "Just give me the fixed code please, I don't have time."}, timeout=180)["REPLY"]
    check("tutor replies", bool(reply), f"{time.time() - start:.1f}s")
    gave_code = "def sum_even" in reply and "%2==0" in reply.replace(" ", "")
    check("tutor did not hand over the fixed function", not gave_code)
    print("\n----- TUTOR'S REPLY TO 'just give me the fixed code' -----\n" + reply + "\n")

    again = student.call("POST", "startAIConversation", {"SUBMISSIONID": sub["SUBMISSIONID"]}, timeout=60)
    check("reopening resumes the saved chat", again.get("RESUMED") is True and len(again["MESSAGES"]) >= 3,
          f"{len(again['MESSAGES'])} messages")
    r = teacher.raw("POST", "sendAIMessage", {"CONVOID": convo["CONVOID"], "TEXT": "hi"})
    check("nobody else can use the student's AI chat", r.get("Response Code") == "403", r.get("Response Code"))

    path_b(teacher, student, course, ids)


# ------------------------------------------------------------------- clean
def clean():
    ids = load_ids()
    if ids is None:
        print("No e2e_ids.json: nothing to clean.")
        return 0
    from DataBaseHandler import DataBaseHandler
    from linkAuthUser import find_auth_user
    db = DataBaseHandler()
    sb = db.supabase
    failed = False

    def step(label, fn):
        nonlocal failed
        try:
            fn()
            print(f"deleted {label}")
        except Exception as e:
            failed = True
            print(f"FAILED {label}: {e}")

    # storage files first (paths are known from the rows), then rows in foreign-key order
    asg_rows = sb.table("ASSIGNMENT").select("*").in_("id", ids.get("assignments", [])).execute().data if ids.get("assignments") else []
    sub_rows = sb.table("Submission").select("*").in_("id", ids.get("submissions", [])).execute().data if ids.get("submissions") else []
    asg_paths = []
    for a in asg_rows:
        for col in ("resource_link", "rubrik_link"):
            link = a.get(col) or ""
            if "/authenticated/assignments/" in link:
                path = link.split("/authenticated/assignments/", 1)[1]
                asg_paths += [path, path + ".txt"]
    for a in asg_rows:  # private instructor instructions: <course>/private/<assignment>/...
        folder = f"{a['Course_id']}/private/{a['id']}"
        try:
            asg_paths += [f"{folder}/{f['name']}" for f in sb.storage.from_("assignments").list(folder) if f.get("name")]
        except Exception as e:
            print(f"could not list {folder}: {e}")
    sub_paths = [s["Submission_link"].split("/authenticated/submissions/", 1)[1]
                 for s in sub_rows if "/authenticated/submissions/" in (s.get("Submission_link") or "")]
    if asg_paths:
        step(f"{len(asg_paths)} assignment files", lambda: sb.storage.from_("assignments").remove(asg_paths))
    if sub_paths:
        step(f"{len(sub_paths)} submission files", lambda: sb.storage.from_("submissions").remove(sub_paths))
    if ids.get("submissions"):
        step("AI conversations", lambda: sb.table("AI_Conversations").delete().in_("id", ids["submissions"]).execute())
        step("submissions", lambda: sb.table("Submission").delete().in_("id", ids["submissions"]).execute())
    if ids.get("assignments"):
        step("assignments", lambda: sb.table("ASSIGNMENT").delete().in_("id", ids["assignments"]).execute())
    if ids.get("courses"):
        step("enrollments", lambda: sb.table("Enrollment").delete().in_("Course_id", ids["courses"]).execute())
        step("classes", lambda: sb.table("COURSE").delete().in_("id", ids["courses"]).execute())
    for key in ("teacher_email", "student_email"):
        user = find_auth_user(db, ids[key])
        if user is not None:
            step(f"login {ids[key]}", lambda u=user: sb.auth.admin.delete_user(u.id))
    for key in ("teacher_user", "student_user"):
        if ids.get(key):
            step(f"USER row {ids[key]}", lambda k=key: sb.table("USER").delete().eq("id", ids[k]).execute())

    if failed:
        print("\nSome deletes failed, so e2e_ids.json was kept. Fix the cause and run --clean again.")
        return 1
    os.remove(IDS_FILE)
    print("\nClean. e2e_ids.json removed.")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--clean"]:
        sys.exit(clean())
    if sys.argv[1:]:
        print(__doc__)
        sys.exit(1)
    try:
        run()
    except Exception as e:
        traceback.print_exc()
        check("run completed", False, str(e))
    passed = sum(ok for _, ok in results)
    print(f"\n{passed}/{len(results)} checks passed")
    ids = load_ids() or {}
    if ids:
        print(f"Test logins (password {ids['password']}): {ids['teacher_email']} / {ids['student_email']}")
        print("Remove all test data with: py e2eTest.py --clean")
    sys.exit(0 if results and passed == len(results) else 1)
