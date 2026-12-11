"""Generates Docs/Architecture/Server_Architecture.svg and System_Block_Diagram.svg."""
import html
import os
import sys

OUT = sys.argv[1]

SANS = "Inter, 'Segoe UI', Arial, sans-serif"
MONO = "'JetBrains Mono', Consolas, 'Courier New', monospace"
TEXT, SUB, NOTE, ARROW = "#1b2433", "#3d4a5c", "#5b6577", "#4a5568"

C = {  # fill, stroke
    "client": ("#f1f4f8", "#5b6b80"),
    "group": ("#eef5ff", "#2f6fdb"),
    "inner": ("#ffffff", "#9cc0f5"),
    "svc": ("#f5f9ff", "#5a8fe0"),
    "ai": ("#f6f1ff", "#8b45e6"),
    "helper": ("#fbf8ff", "#b48af0"),
    "db": ("#e9f9f1", "#16976b"),
    "ext": ("#fff5eb", "#e2661c"),
    "env": ("#fffbe8", "#d4a017"),
    "eval": ("#e8f7f7", "#0e8a8a"),
}


def esc(s):
    return html.escape(s, quote=False)


class SVG:
    def __init__(self, w, h):
        self.w, self.h, self.p = w, h, []

    def rect(self, x, y, w, h, kind, rx=14, sw=2.5, dash=None, fill=None, stroke=None):
        f, s = C.get(kind, (None, None))
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.p.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill or f}" '
                      f'stroke="{stroke or s}" stroke-width="{sw}"{d}/>')

    def text(self, x, y, runs, size=18, weight=400, fill=TEXT, mono=False, italic=False, anchor="start",
             rotate=False, spacing=None):
        if isinstance(runs, str):
            runs = [(runs, mono)]
        t = f' transform="rotate(-90 {x} {y})"' if rotate else ""
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        spans = "".join(f'<tspan font-family="{MONO if m else SANS}">{esc(s)}</tspan>' for s, m in runs)
        self.p.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
                      f'text-anchor="{anchor}"{" font-style=\"italic\"" if italic else ""}{ls}{t}>{spans}</text>')

    def line(self, pts, end=True, start=False, dash=None, color=ARROW, sw=2.5, marker="ah"):
        d = " ".join(f"{x},{y}" for x, y in pts)
        m = (f' marker-end="url(#{marker})"' if end else "") + (f' marker-start="url(#{marker})"' if start else "")
        da = f' stroke-dasharray="{dash}"' if dash else ""
        self.p.append(f'<polyline points="{d}" fill="none" stroke="{color}" stroke-width="{sw}"{da}{m}/>')

    def save(self, name, title):
        defs = "".join(
            f'<marker id="{i}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="15" markerHeight="15" '
            f'markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>'
            for i, c in (("ah", ARROW), ("ahy", "#c4930f"), ("ahw", "#9aa7bb")))
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
               f'viewBox="0 0 {self.w} {self.h}" font-family="{SANS}">\n<title>{esc(title)}</title>\n'
               f'<defs>{defs}</defs>\n<rect width="100%" height="100%" fill="#ffffff"/>\n'
               + "\n".join(self.p) + "\n</svg>\n")
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
            f.write(svg)


# =============================================================== server architecture
s = SVG(2800, 2060)
s.text(40, 68, "CSDP 490 Team 2 — Server architecture", 44, 700)
s.text(40, 110, "How a request moves from the portal or a test client through the server to the evaluator, "
                "the database and the AI tutor  ·  updated Dec 2026", 22, fill=SUB)

# ---- left column
s.rect(40, 160, 380, 170, "ext")
s.text(70, 205, "Supabase Auth", 26, 700)
s.text(70, 242, "sign-in · sign-up · password reset", 18, fill=SUB)
s.text(70, 274, "app_metadata.user_row_id", 17, mono=True, fill=SUB)
s.text(70, 306, "links a login to its USER row", 17, italic=True, fill=NOTE)

s.rect(40, 400, 380, 300, "client")
s.text(70, 445, "Student portal", 26, 700)
s.text(70, 478, "React + TypeScript · browser", 18, fill=SUB)
s.text(70, 520, "Login · Signup · Reset", 18)
s.text(70, 550, "Dashboard · TeacherDashboard", 18)
s.text(70, 580, "ChatBox · PathBControls", 18)
s.text(70, 628, "publishable key only —", 17, italic=True, fill=NOTE)
s.text(70, 654, "never the secret key", 17, italic=True, fill=NOTE)
s.line([(230, 400), (230, 332)])
s.text(245, 374, "sign in", 17, italic=True, fill=SUB)

s.rect(40, 760, 380, 290, "client")
s.text(70, 805, "Test clients", 26, 700)
s.text(70, 845, "driver.py · testClient.py", 17, mono=True)
s.text(70, 875, "e2eTest.py", 17, mono=True)
s.text(70, 903, "full teacher → student → tutor run", 17, fill=SUB)
s.text(70, 950, "Team 1 evaluator", 22, 700)
s.text(70, 980, "planned · posts eval-record/1.0", 17, fill=SUB)
s.text(70, 1008, "submitEvaluation", 17, mono=True, fill=SUB)

s.rect(40, 1110, 380, 240, "client", dash="10 7")
s.text(70, 1155, "Offline tests", 24, 700)
s.text(70, 1192, "test_pathB.py", 17, mono=True)
s.text(70, 1220, "test_contract.py", 17, mono=True)
s.text(70, 1248, "freeze_dataset.py", 17, mono=True)
s.text(70, 1290, "no Supabase, no Claude:", 17, italic=True, fill=NOTE)
s.text(70, 1316, "fake model + frozen dataset", 17, italic=True, fill=NOTE)

s.rect(40, 1520, 380, 200, "env", dash="10 7")
s.text(70, 1562, ".env", 26, 700)
s.text(70, 1600, "SUPABASE_URL", 17, mono=True)
s.text(70, 1630, "SUPABASE_SECRET_KEY", 17, mono=True)
s.text(70, 1660, "ANTHROPIC_API_KEY", 17, mono=True)
s.text(70, 1698, "server only · git-ignored", 16, italic=True, fill=NOTE)
s.line([(420, 1610), (558, 1610)], dash="8 6", color="#c4930f", marker="ahy")
s.text(490, 1596, "keys", 17, italic=True, fill=SUB, anchor="middle")

# legend
s.rect(40, 1800, 380, 230, "client", fill="#ffffff", stroke="#cbd2dc", sw=1.5)
s.text(70, 1838, "Legend", 20, 700)
for i, (kind, label) in enumerate((("group", "server code (Server/)"), ("ai", "AI tutor and Path B"),
                                    ("eval", "evaluator, router, datasets"), ("db", "database layer"),
                                    ("ext", "external service"), ("client", "client or test"))):
    y = 1862 + i * 27
    s.rect(70, y, 30, 18, kind, rx=4, sw=2)
    s.text(114, y + 15, label, 16, fill=SUB)

# client arrows
s.line([(420, 450), (558, 450)], start=True)
s.text(490, 436, "WS :8343", 17, italic=True, fill=SUB, anchor="middle")
s.text(490, 478, "JSON", 17, italic=True, fill=SUB, anchor="middle")
s.line([(560, 250), (422, 250)])
s.text(490, 236, "verify token", 16, italic=True, fill=SUB, anchor="middle")
s.line([(420, 790), (593, 790)], start=True)
s.text(507, 776, "TCP :8342", 17, italic=True, fill=SUB, anchor="middle")
s.text(507, 816, "JSON + \\n", 17, italic=True, fill=SUB, anchor="middle")

# ---- WebSocket bridge
s.rect(560, 160, 840, 340, "group")
s.text(590, 203, [("WebSocketServer.py — ", False), ("WebSocketBridge", True)], 26, 700)
for i, (name, desc) in enumerate((
        ("client()", "ws://127.0.0.1:8343 · one worker thread per request"),
        ("login", "AuthService.login(TOKEN) → this connection's USER row"),
        ("USERID", "filled in by the server on user-scoped requests"),
        ("TCP_ONLY", "routeSubmission / submitEvaluation from a browser → 403"),
        ("→ Server", "not signed in → 401 · else Server.handle_Requests()"))):
    y = 255 + i * 45
    s.text(590, y, name, 19, 700, mono=True)
    s.text(760, y, desc, 18, fill=SUB)

# ---- SocketServer
s.rect(560, 560, 840, 880, "group")
s.text(590, 603, [("SocketServer.py — ", False), ("Server", True)], 26, 700)
s.rect(595, 625, 640, 90, "inner", rx=10, sw=2)
s.text(620, 660, "start()", 21, 700, mono=True)
s.text(620, 696, "bind 127.0.0.1:8342 · listen(5) · also starts the WebSocket", 17, fill=SUB)
s.line([(915, 715), (915, 743)])
s.rect(595, 745, 640, 90, "inner", rx=10, sw=2)
s.text(620, 780, "handle_Client()", 21, 700, mono=True)
s.text(620, 816, "thread per client · handshake → read_message() → emit()", 17, fill=SUB)
s.line([(915, 835), (915, 863)])
s.rect(595, 865, 770, 90, "inner", rx=10, sw=2)
s.text(620, 900, "handle_Requests()", 21, 700, mono=True)
s.text(620, 936, "check envelope · route on METHOD (else 400) · crash → 500", 17, fill=SUB)
s.line([(1300, 500), (1300, 863)])
s.text(1328, 700, "same handler", 16, italic=True, fill=SUB, anchor="middle", rotate=True)
s.line([(760, 955), (760, 993)])
s.text(745, 982, "GET", 17, italic=True, fill=SUB, anchor="end")
s.line([(1160, 955), (1160, 993)])
s.text(1175, 982, "POST", 17, italic=True, fill=SUB)

s.rect(595, 995, 355, 415, "inner", rx=10, sw=2)
s.text(620, 1032, "handle_get()", 21, 700, mono=True)
for y, t in ((1068, "GET_ROUTES (INFO, BY)"), (1094, "→ getattr(db, method)(id)"),
             (1130, "userInfo · AssignmentInfo"), (1156, "getCourseInfo · Enrollement"),
             (1192, "StudentList → TeacherService"), (1218, "sessionInfo → own row only"),
             (1254, "reportInfo → 501"), (1280, "not found → 404"), (1306, "DB raises → 500")):
    s.text(620, y, t, 16, mono=True, fill=SUB)

s.rect(975, 995, 390, 415, "inner", rx=10, sw=2)
s.text(1000, 1032, "handle_post()", 21, 700, mono=True)
for y, t, head in ((1064, "STUDENT", True), (1088, "createSubmission", False),
                   (1110, "startAIConversation · sendAIMessage", False), (1132, "updateSession · recordAnswer", False),
                   (1162, "TEACHER", True), (1186, "createCourse · enroll/unenroll", False),
                   (1208, "createAssignment · assignmentFile", False), (1230, "assignmentProgress", False),
                   (1260, "PATH B INSTRUCTOR", True), (1284, "pathbSettings · Review · Comment", False),
                   (1306, "pathbOverride · Terminate", False), (1328, "pathbReopen · Export", False),
                   (1358, "EVALUATOR · TCP ONLY", True), (1382, "routeSubmission · submitEvaluation", False)):
    if head:
        s.text(1000, y, t, 13, 700, fill="#2f6fdb", spacing=1.2)
    else:
        s.text(1000, y, t, 15, mono=True, fill=SUB)

# bus from handle_post to the services
s.line([(1365, 1200), (1440, 1200)], end=False)
s.line([(1440, 222), (1440, 1250)], end=False)
for y in (222, 387, 567, 747, 927, 1250):
    s.line([(1440, y), (1478, y)])
s.text(1466, 1032, "calls", 16, italic=True, fill=SUB, anchor="middle", rotate=True)

# ---- services
def svc(y, h, name, lines):
    s.rect(1480, y, 660, h, "svc")
    s.text(1510, y + 38, name, 22, 700, mono=True)
    for i, (t, mono) in enumerate(lines):
        s.text(1510, y + 72 + i * 28, t, 16 if mono else 17, mono=mono, fill=SUB)

svc(160, 125, "TeacherService.py", [("create_course · list_students · enroll · unenroll", True),
                                    ("the teacher must own the course, else 403", False)])
svc(310, 155, "AssignmentService.py", [("create_assignment · file_link · config · settings", True),
                                       ("PDF / DOCX → assignments bucket + extracted text", False),
                                       ("private: instructor instructions, config.json", False)])
svc(490, 155, "SubmissionService.py", [("create_submission", True),
                                       ("must be enrolled · same file as last upload → 409", False),
                                       ("stores the file, then has it evaluated", False)])
s.line([(1810, 645), (1810, 668)])
svc(670, 155, "EvaluationService.py", [("evaluate · current_record · accept_external", True),
                                       ("mock evaluator → eval-record/1.0", False),
                                       ("saved to Review_Sessions · logged to PathB_Events", False)])
svc(850, 155, "PathBInstructor.py", [("settings · review · comment · override", True),
                                     ("terminate · reopen · export (CSV)", True),
                                     ("teacher must own the assignment · reasons logged", False)])

# ---- far right column
s.rect(2220, 160, 540, 125, "client")
s.text(2250, 198, "Server/policy/", 22, 700, mono=True)
s.text(2250, 232, [("taxonomy.json", True), ("  → Classifier", False)], 16, fill=SUB)
s.text(2250, 260, [("answer_rubric.json", True), ("  → AnswerScorer", False)], 16, fill=SUB)

s.rect(2220, 310, 540, 180, "eval", dash="10 7")
s.text(2250, 350, "Datasets/  (frozen v1.0)", 22, 700)
s.text(2250, 386, "3 assignments: config.json, specimens,", 17, fill=SUB)
s.text(2250, 414, "recorded test results", 17, fill=SUB)
s.text(2250, 452, "labels.json · FROZEN.json", 16, mono=True, fill=SUB)
s.line([(2490, 560), (2490, 492)])
s.text(2505, 532, "replays", 16, italic=True, fill=SUB)

s.rect(2220, 560, 540, 445, "eval")
s.text(2250, 600, "Evaluator/ + Router/", 24, 700)
s.text(2250, 628, "no student code runs on the server", 16, italic=True, fill=NOTE)
for i, (name, desc) in enumerate((
        ("mock_evaluator.py", "upload check → config → static → replay"),
        ("static_check.py", "ast.parse · prohibited actions · rules"),
        ("replay.py", "recorded results from Datasets/"),
        ("router.py · router_endpoint.py", "route_decision → PASS / FAIL / MANUAL_REVIEW"),
        ("eval_record.py", "eval-record/1.0 · validate · source_hash"))):
    y = 670 + i * 64
    s.text(2250, y, name, 17, 700, mono=True)
    s.text(2250, y + 25, desc, 16, fill=SUB)
s.line([(2140, 747), (2218, 747)])
s.text(2180, 735, "evaluate()", 14, italic=True, fill=SUB, anchor="middle")

# ---- AIService
s.rect(1480, 1060, 1280, 370, "ai")
s.text(1510, 1103, [("AIService.py — ", False), ("AIService", True)], 26, 700)
for i, (name, desc) in enumerate((
        ("_authorize()", "student owns the submission and is enrolled, else 403 / 404"),
        ("start_conversation()", "first call: _route() → kickoff + first reply · later: RESUMED"),
        ("_route()", "PASS → Path A · FAIL → intake → Path B · no tests → AI check · else teacher"),
        ("send_message()", "≤ 4,000 chars · 50k-token cap → 429 · closed by teacher → 409 · scores answers"),
        ("_reply()", "Path B replies must pass HintValidator (2 retries, then a safe fallback hint)"),
        ("course_progress()", "Student Progress tab: path, hint level, escalations"))):
    y = 1150 + i * 42
    s.text(1510, y, name, 20, 700, mono=True)
    s.text(1830, y, desc, 18, fill=SUB)
s.text(1510, 1405, "CONVOID = SUBMISSIONID · one lock per conversation · fetch_text(): Supabase host only, "
                   "200 KB max · model failure → 502", 17, italic=True, fill=NOTE)

s.line([(2170, 1430), (2170, 1488)])
s.text(2185, 1466, "uses", 16, italic=True, fill=SUB)
helpers = (("PathBIntake.py", "validates the FAIL record before Path B", "failing tests → Path B issues"),
           ("PathB.py", "hint ladder: levels 1–3, then escalate", "diagnosis, AI-check, Path A/B prompts"),
           ("HintValidator.py", "every Path B hint: no code, no line", "numbers, no fixes, no defect codes"),
           ("Classifier.py", "eval record → issue category", "taxonomy from policy/"),
           ("AnswerScorer.py", "scores Path B answers 0–2", "rubric from policy/"),
           ("AgentInterface.py · Teacher", "system prompt · kickoff · history", "respond_checked() → complete()"))
for i, (name, a, b) in enumerate(helpers):
    x, y = 1580 + (i % 3) * 400, 1490 + (i // 3) * 140
    s.rect(x, y, 380, 120, "helper", rx=12, sw=2)
    s.text(x + 22, y + 36, name, 19, 700, mono=True)
    s.text(x + 22, y + 68, a, 16, fill=SUB)
    s.text(x + 22, y + 94, b, 16, fill=SUB)

# ---- database layer and external services
s.rect(560, 1520, 840, 190, "db")
s.text(590, 1562, "DataBaseHandler.py", 26, 700)
s.text(1370, 1562, "used by every service", 16, italic=True, fill=NOTE, anchor="end")
for i, t in enumerate(("getUser · getUserByAuth · getCoursebyId · getCourseByTeacher",
                       "getAssignment(ByCourse) · getEnrollmentBy… · getSubmission(s…)",
                       "get / create / updateAIConversation · get / save / updateSession",
                       "logEvent → PathB_Events · eventsFor · countAttempts · one()")):
    s.text(590, 1598 + i * 26, t, 16, mono=True, fill=SUB)
s.line([(760, 1410), (760, 1518)])
s.text(775, 1478, "getattr(db, method)(id)", 16, italic=True, fill=SUB)
s.line([(1480, 1395), (1425, 1395), (1425, 1580), (1402, 1580)])

s.line([(980, 1710), (980, 1798)])
s.text(995, 1760, "supabase-py", 17, italic=True, fill=SUB)
s.rect(560, 1800, 840, 210, "ext")
s.text(590, 1842, "Supabase Postgres", 26, 700)
s.text(590, 1880, "USER · COURSE · Enrollment · ASSIGNMENT · Submission", 18, fill=SUB)
s.text(590, 1910, "AI_Conversations · Review_Sessions · PathB_Events", 18, fill=SUB)
s.text(590, 1952, "service role key — bypasses Row Level Security, so the server's own checks decide access",
       16, italic=True, fill=NOTE)

s.line([(1400, 1650), (1440, 1650), (1440, 1905), (1478, 1905)])
s.text(1462, 1780, "storage", 16, italic=True, fill=SUB, anchor="middle", rotate=True)
s.line([(1520, 1430), (1520, 1798)])
s.text(1546, 1615, "HTTPS GET submission file", 16, italic=True, fill=SUB, anchor="middle", rotate=True)
s.rect(1480, 1800, 660, 210, "ext")
s.text(1510, 1842, "Supabase Storage", 26, 700)
s.text(1510, 1880, [("submissions/", True), ("  student uploads (text)", False)], 17, fill=SUB)
s.text(1510, 1910, [("assignments/", True), ("  sheet, rubric + extracted .txt", False)], 17, fill=SUB)
s.text(1510, 1940, [("…/private/", True), ("  instructions, config.json", False)], 17, fill=SUB)
s.text(1510, 1980, "private buckets · 5-minute signed links for viewing", 16, italic=True, fill=NOTE)

s.line([(2570, 1750), (2570, 1798)])
s.text(2585, 1780, "SDK", 16, italic=True, fill=SUB)
s.rect(2220, 1800, 540, 210, "ext")
s.text(2250, 1842, "Anthropic API", 26, 700)
s.text(2250, 1880, "claude-sonnet-5-5", 18, mono=True)
s.text(2250, 1912, "tutor replies · Path B diagnosis", 17, fill=SUB)
s.text(2250, 1940, "AI check · answer scoring", 17, fill=SUB)
s.text(2250, 1980, "every call goes through Teacher.complete()", 16, italic=True, fill=NOTE)

s.save("Server_Architecture_Detailed.svg", "CSDP 490 Team 2 — Server architecture")

# =============================================================== system block diagram
b = SVG(1600, 740)
b.text(40, 56, "CSDP 490 Team 2 — System block diagram", 32, 700)
b.text(40, 90, "Current version (Dec 2026): one machine, localhost", 18, fill=SUB)

b.rect(40, 260, 320, 190, "client", fill="#ffffff", stroke="#5b6b80")
for i, (t, w, sz) in enumerate((("Student Portal", 700, 24), ("React + TypeScript", 400, 17),
                                ("Dashboards · AI chat", 400, 17), ("Path B controls", 400, 17),
                                ("(browser)", 400, 17))):
    b.text(200, 305 + i * 32, t, sz, w, anchor="middle", fill=TEXT if i == 0 else SUB)

b.rect(480, 190, 600, 330, "x", rx=16, fill="#0f1f3d", stroke="#0f1f3d")
b.text(780, 238, "Python Server", 26, 700, fill="#ffffff", anchor="middle")
for i, t in enumerate(("WebSocketServer.py · login (:8343)",
                       "SocketServer.py · routing (TCP :8342)",
                       "Teacher · Assignment · Submission services",
                       "EvaluationService · PathBIntake",
                       "AIService · PathB · HintValidator",
                       "AnswerScorer · Classifier · PathBInstructor",
                       "DataBaseHandler")):
    b.text(780, 282 + i * 32, t, 17, fill="#dbe4f3", anchor="middle")

def ext(y, h, lines):
    b.rect(1200, y, 360, h, "ext", fill="#ffffff", stroke="#7d8aa0", sw=2)
    for i, (t, kind) in enumerate(lines):
        b.text(1380, y + 40 + i * 28, t, 22 if kind == "h" else 16, 700 if kind == "h" else 400,
               fill=TEXT if kind == "h" else (NOTE if kind == "i" else SUB), mono=kind == "m",
               italic=kind == "i", anchor="middle")

ext(120, 150, (("Supabase", "h"), ("Postgres tables", ""), ("Storage · Auth", ""), ("service role key", "i")))
ext(300, 160, (("Claude API", "h"), ("claude-sonnet-5-5", "m"), ("tutor replies · Path B diagnosis", ""),
               ("AI check · answer scoring", "")))
ext(490, 160, (("Mock evaluator + Router", "h"), ("static checks · frozen Datasets/ replay", ""),
               ("PASS / FAIL / MANUAL_REVIEW", "m"), ("no student code runs", "i")))

b.line([(200, 260), (200, 150), (1198, 150)])
b.text(620, 138, "Sign-in (Supabase Auth, publishable key)", 16, italic=True, fill=SUB, anchor="middle")
b.line([(360, 355), (478, 355)], start=True)
b.text(420, 340, "WebSocket", 16, italic=True, fill=SUB, anchor="middle")
b.text(420, 378, "JSON", 16, italic=True, fill=SUB, anchor="middle")
b.line([(1080, 250), (1198, 205)])
b.text(1118, 200, "supabase-py", 15, italic=True, fill=SUB, anchor="middle")
b.line([(1080, 380), (1198, 380)])
b.text(1140, 368, "SDK", 15, italic=True, fill=SUB, anchor="middle")
b.line([(1080, 470), (1198, 560)])
b.text(1112, 535, "in-process", 15, italic=True, fill=SUB, anchor="middle")

b.rect(530, 610, 500, 90, "x", rx=12, sw=2, dash="9 6", fill="#ffffff", stroke="#9aa7bb")
b.text(780, 648, "Team 1 evaluator", 20, 700, anchor="middle", fill=SUB)
b.text(780, 678, "planned · sandboxed tests", 16, italic=True, fill=NOTE, anchor="middle")
b.line([(780, 610), (780, 522)], dash="8 6", color="#9aa7bb", marker="ahw")
b.text(795, 572, "TCP :8342 · submitEvaluation (eval-record/1.0)", 15, italic=True, fill=NOTE)
b.line([(1030, 670), (1198, 640)], dash="8 6", color="#9aa7bb", marker="ahw")
b.text(1150, 690, "will replace", 15, italic=True, fill=NOTE, anchor="middle")

b.save("System_Block_Diagram.svg", "CSDP 490 Team 2 — System block diagram")


# =============================================================== simplified server architecture (fits a Word page)
m = SVG(1200, 1010)
m.text(60, 52, "Server architecture (simplified)", 34, 700)


def blk(x, y, w, h, kind, title, lines, size=19, tsize=23):
    m.rect(x, y, w, h, kind, rx=12)
    m.text(x + w / 2, y + 38, title, tsize, 700, anchor="middle")
    for i, t in enumerate(lines):
        m.text(x + w / 2, y + 70 + i * 26, t, size, fill=SUB, anchor="middle")


blk(60, 90, 460, 100, "client", "Student portal (browser)", ["React + TypeScript · dashboards · chat"])
blk(680, 90, 460, 100, "client", "Test clients · Team 1 evaluator", ["e2eTest.py, driver.py · evaluator (planned)"])
blk(60, 255, 460, 110, "group", "WebSocketServer.py", ["port 8343 · checks sign-in", "fills in the user's ID"])
blk(680, 255, 460, 110, "group", "SocketServer.py", ["port 8342 · routes GET / POST", "one request handler for both ports"])
m.line([(290, 190), (290, 253)], start=True)
m.text(305, 228, "WebSocket", 18, italic=True, fill=SUB)
m.line([(910, 190), (910, 253)], start=True)
m.text(925, 228, "TCP", 18, italic=True, fill=SUB)
m.line([(520, 310), (678, 310)])
m.text(599, 298, "requests", 18, italic=True, fill=SUB, anchor="middle")

# services
m.line([(910, 365), (910, 405)], end=False)
m.line([(185, 405), (1015, 405)], end=False)
cols = ((60, "svc", "Course services", ["Teacher · Assignment ·", "Submission services", "classes, files, uploads"]),
        (337, "svc", "EvaluationService", ["checks every upload", "PASS / FAIL /", "MANUAL_REVIEW"]),
        (613, "ai", "AIService", ["the AI tutor chat", "Path A: questions", "Path B: hints, 3 levels"]),
        (890, "svc", "PathBInstructor", ["teacher controls:", "review · override", "close · export"]))
for x, kind, title, lines in cols:
    m.line([(x + 125, 405), (x + 125, 438)])
    blk(x, 440, 250, 140, kind, title, lines, size=18, tsize=22)
m.text(940, 395, "calls", 17, italic=True, fill=SUB)

# helpers
blk(60, 650, 250, 140, "db", "DataBaseHandler", ["reads and writes", "all tables · used by", "every service"], 18, 22)
blk(337, 650, 250, 140, "eval", "Evaluator + Router", ["static checks + replayed", "test results", "no student code runs"], 18, 22)
blk(613, 650, 250, 140, "helper", "Path B modules", ["intake · hint ladder", "hint validator", "answer scorer"], 18, 22)
for x in (185, 462, 738):
    m.line([(x, 580), (x, 648)])

# external services
blk(60, 860, 500, 100, "ext", "Supabase", ["sign-in · Postgres tables · file storage"])
blk(613, 860, 527, 100, "ext", "Anthropic Claude API", ["claude-sonnet-5-5 · tutor replies and checks"])
m.line([(185, 790), (185, 858)])
m.text(200, 830, "supabase-py", 17, italic=True, fill=SUB)
m.line([(738, 790), (738, 858)])
m.text(753, 830, "Anthropic SDK", 17, italic=True, fill=SUB)
m.line([(60, 330), (34, 330), (34, 910), (58, 910)])
m.text(24, 620, "verify sign-in", 17, italic=True, fill=SUB, anchor="middle", rotate=True)
m.text(60, 995, "Secret keys stay in Server/.env on the server; the browser only has Supabase's publishable key.",
       17, italic=True, fill=NOTE)
m.save("Server_Architecture.svg", "Server architecture (simplified)")
print("ok")
