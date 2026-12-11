"""
Assignment files (the assignment sheet and its rubric) for the student-portal.

A teacher creates an assignment from the dashboard with a description and, optionally, a PDF
or DOCX for the assignment and one for the rubric. The browser sends each file base64 encoded;
the server stores it in the private Supabase Storage bucket "assignments" with the service key
(no Storage RLS policies needed, same as SubmissionService) and saves the links in the
ASSIGNMENT row's resource_link / rubrik_link columns.

At upload the text is pulled out of each file (pypdf / python-docx) and stored next to it as
"<path>.txt". The AI tutor reads those texts (assignment_texts) so it can review a student's
work against the real assignment and rubric. Students and the owning teacher can open the
original files through short-lived signed links (file_link).

INSTRUCTOR INSTRUCTIONS (the third, optional file: e.g. the instructor reference, defect key and
hint ladder from the Docs/Test packets) are PRIVATE:
  * only the class's teacher can open them (file_link refuses students with 403);
  * the ASSIGNMENT table has no column for them, so they live at a fixed Storage path,
    "<COURSEID>/private/<ASSIGNMENTID>/<time>-instructions-<file>" (+ ".txt"), found from the
    assignment's id. Nothing about them is in the rows students can read;
  * the AI only gets their text in the private Path B check (PathB.py), never in the student's chat.

ASSIGNMENT CONFIG (the fourth, optional file: config.json, assignment-config/1.0, see
Evaluator/assignment_config.py and Datasets/*/config.json) is PRIVATE in the same way. It holds the
test suite (with hidden expected outputs), the requirement / learning-outcome map, the instructor's
hint ladder and the Path B policy. It is stored at "<COURSEID>/private/<ASSIGNMENTID>/<time>-config.json".
Without it, uploads go to MANUAL_REVIEW (no test suite), as the router contract says.
"""
import paths  # noqa: F401  (Evaluator/ on the import path)
import base64
import binascii
import io
import json
import threading
import time
import traceback

from DataBaseHandler import (
    ASSIGNMENT, ASSIGNMENT_ID, ASSIGNMENT_COURSE_ID, ASSIGNMENT_TEACHER_ID,
    ASSIGNMENT_RESOURCE_LINK, ASSIGNMENT_RUBRIK, ASSIGNMENT_DESCRIPTION,
    COURSE_TEACHER_ID, ENROLL_COURSE_ID,
)
from SubmissionService import safe_name
from assignment_config import validate_config

BUCKET = "assignments"
MAX_FILE_BYTES = 10 * 1024 * 1024       # per file, after base64 decoding
MAX_DESCRIPTION = 4000
MAX_TEXT_CHARS = 15_000                 # per file, what the AI tutor is given
SIGNED_LINK_SECONDS = 300
KINDS = {"assignment": ASSIGNMENT_RESOURCE_LINK, "rubric": ASSIGNMENT_RUBRIK}  # students may open these
PRIVATE_KIND = "instructions"                                                      # teacher only
CONFIG_KIND = "config"                                                             # teacher only, JSON
ALL_KINDS = (*KINDS, PRIVATE_KIND, CONFIG_KIND)
MAX_CONFIG_BYTES = 512 * 1024
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def ok(message):
    return {"Response Code": "200", "MESSAGE": message}


def err(code, text):
    return {"Response Code": code, "MESSAGE": {"ERROR": text}}


def extension(name):
    name = str(name or "").lower()
    return next((ext for ext in CONTENT_TYPES if name.endswith(ext)), None)


def extract_text(data, ext):
    """Plain text of a PDF or DOCX, or None if nothing could be read (e.g. a scanned PDF)."""
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
        else:
            from docx import Document
            doc = Document(io.BytesIO(data))
            parts = [p.text for p in doc.paragraphs]
            for table in doc.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text.strip() for cell in row.cells))
            text = "\n".join(parts)
    except Exception:
        traceback.print_exc()
        return None
    text = text.strip()
    return text or None


class AssignmentService:
    def __init__(self, database, supabase_url, teachers):
        self.db = database
        self.teachers = teachers  # TeacherService, for the "is this the teacher's course" check
        self.supabase_url = (supabase_url or "").rstrip("/")
        self.link_prefix = f"{self.supabase_url}/storage/v1/object/authenticated/{BUCKET}/"
        self._bucket_ready = False
        self._bucket_lock = threading.Lock()
        self._text_cache = {}  # storage path -> extracted text (or None)
        self._private_cache = {}  # assignment id -> instructions storage path (or None)
        self._config_cache = {}   # assignment id -> parsed assignment config (or None)
        self._settings_cache = {} # assignment id -> instructor's Path B settings (dict, {} = none saved)

    def _storage(self):
        with self._bucket_lock:
            storage = self.db.supabase.storage
            if not self._bucket_ready:
                try:
                    storage.get_bucket(BUCKET)
                except Exception:
                    storage.create_bucket(BUCKET, options={"public": False})
                    print(f"Created private storage bucket '{BUCKET}'")
                self._bucket_ready = True
            return storage.from_(BUCKET)

    def _path_of(self, link):
        """Storage path for a link this service made; None for anything else (e.g. example.com)."""
        link = str(link or "")
        return link[len(self.link_prefix):] if self.supabase_url and link.startswith(self.link_prefix) else None

    # ------------------------------------------------------------------ create
    def create_assignment(self, user_id, course_id, description, files):
        problem = self.teachers._own_course(user_id, course_id)
        if problem:
            return problem
        description = str(description or "").strip()
        if not description:
            return err("400", "The assignment needs a description")
        if len(description) > MAX_DESCRIPTION:
            return err("400", f"The description is too long (max {MAX_DESCRIPTION} characters)")
        if files is not None and not isinstance(files, dict):
            return err("400", "FILES must be an object")

        # Check every file before storing any of them
        uploads = []
        for kind, f in (files or {}).items():
            if kind not in ALL_KINDS or f is None:
                continue
            if not isinstance(f, dict):
                return err("400", f"FILES.{kind} must be an object with NAME and DATA")
            name = str(f.get("NAME") or "")
            ext = ".json" if kind == CONFIG_KIND else extension(name)
            if kind == CONFIG_KIND and not name.lower().endswith(".json"):
                return err("400", "The assignment config must be a .json file")
            if ext is None:
                return err("400", f"{name or 'The ' + kind + ' file'} must be a PDF or DOCX")
            try:
                data = base64.b64decode(str(f.get("DATA") or ""), validate=True)
            except (binascii.Error, ValueError):
                return err("400", f"{name} could not be decoded")
            if not data:
                return err("400", f"{name} is empty")
            if len(data) > (MAX_CONFIG_BYTES if kind == CONFIG_KIND else MAX_FILE_BYTES):
                return err("400", f"{name} is too large")
            if kind == CONFIG_KIND:
                try:
                    cfg = json.loads(data.decode("utf-8-sig"))
                except (UnicodeDecodeError, ValueError) as e:
                    return err("400", f"{name} is not valid JSON: {e}")
                problems = validate_config(cfg)
                if problems:
                    return err("400", f"{name} is not a valid assignment config: " + "; ".join(problems[:8]))
            uploads.append((kind, name, ext, data))

        links, stored, notext, row = {}, [], [], None
        try:
            bucket = self._storage() if uploads else None

            def put(path, kind, ext, data):
                bucket.upload(path, data, {"content-type": CONTENT_TYPES[ext]})
                stored.append(path)
                text = extract_text(data, ext)
                if text is not None:
                    bucket.upload(path + ".txt", text.encode("utf-8"), {"content-type": "text/plain; charset=utf-8"})
                    stored.append(path + ".txt")
                else:
                    notext.append(kind)
                self._text_cache[path] = text

            for kind, name, ext, data in uploads:
                if kind in (PRIVATE_KIND, CONFIG_KIND):
                    continue  # stored under the assignment's id, once the row exists
                path = f"{course_id}/{int(time.time() * 1000)}-{kind}-{safe_name(name)}"
                put(path, kind, ext, data)
                links[KINDS[kind]] = self.link_prefix + path

            row = self.db.one(self.db.supabase.table(ASSIGNMENT).insert([{
                ASSIGNMENT_COURSE_ID: course_id,
                ASSIGNMENT_TEACHER_ID: user_id,
                ASSIGNMENT_DESCRIPTION: description,
                ## "" rather than NULL when there is no file, in case the columns are NOT NULL
                ASSIGNMENT_RESOURCE_LINK: links.get(ASSIGNMENT_RESOURCE_LINK, ""),
                ASSIGNMENT_RUBRIK: links.get(ASSIGNMENT_RUBRIK, ""),
            }]).execute().data)
            if row is None:
                raise RuntimeError("no row returned")

            for kind, name, ext, data in uploads:
                if kind == PRIVATE_KIND:
                    path = (f"{self._private_dir(course_id, row[ASSIGNMENT_ID])}/"
                            f"{int(time.time() * 1000)}-instructions-{safe_name(name)}")
                    put(path, kind, ext, data)
                    self._private_cache[row[ASSIGNMENT_ID]] = path
                elif kind == CONFIG_KIND:
                    path = (f"{self._private_dir(course_id, row[ASSIGNMENT_ID])}/"
                            f"{int(time.time() * 1000)}-config.json")
                    bucket.upload(path, data, {"content-type": "application/json"})
                    stored.append(path)
                    self._config_cache[row[ASSIGNMENT_ID]] = json.loads(data.decode("utf-8-sig"))
        except Exception as e:
            traceback.print_exc()
            if row is not None:  # the private file failed after the row was saved: undo the row too
                try:
                    self.db.supabase.table(ASSIGNMENT).delete().eq(ASSIGNMENT_ID, row[ASSIGNMENT_ID]).execute()
                    self._private_cache.pop(row[ASSIGNMENT_ID], None)
                    self._config_cache.pop(row[ASSIGNMENT_ID], None)
                except Exception:
                    traceback.print_exc()
            if stored:  # don't leave orphaned files behind
                try:
                    self._storage().remove(stored)
                except Exception:
                    traceback.print_exc()
            return err("502", f"Could not save the assignment: {e}")

        return ok({
            "ASSIGNMENTID": row[ASSIGNMENT_ID],
            "COURSEID": course_id,
            "DESCRIPTION": description,
            "HASFILE": ASSIGNMENT_RESOURCE_LINK in links,
            "HASRUBRIC": ASSIGNMENT_RUBRIK in links,
            "HASINSTRUCTIONS": any(kind == PRIVATE_KIND for kind, _, _, _ in uploads),
            "HASCONFIG": any(kind == CONFIG_KIND for kind, _, _, _ in uploads),
            # files whose text couldn't be read (e.g. scanned PDFs): the AI won't see them
            "NOTEXT": notext,
        })

    # ------------------------------------------------------------- view a file
    def file_link(self, user_id, assignment_id, kind):
        if kind not in (*KINDS, PRIVATE_KIND):
            return err("400", "KIND must be 'assignment', 'rubric' or 'instructions'")
        db = self.db
        assignment = db.one(db.getAssignment(assignment_id))
        if assignment is None:
            return err("404", f"Assignment {assignment_id} not found")
        course_id = assignment[ASSIGNMENT_COURSE_ID]
        course = db.one(db.getCoursebyId(course_id))
        is_teacher = course is not None and course.get(COURSE_TEACHER_ID) == user_id
        enrolled = any(e[ENROLL_COURSE_ID] == course_id for e in db.getEnrollmentByUser(user_id))
        if not (is_teacher or enrolled):
            return err("403", "You are not in this class")
        if kind == PRIVATE_KIND and not is_teacher:
            return err("403", "Only the teacher can open the instructor instructions")
        path = self._instructions_path(assignment) if kind == PRIVATE_KIND else self._path_of(assignment.get(KINDS[kind]))
        if path is None:
            return err("404", f"This assignment has no {kind} file")
        try:
            signed = self._storage().create_signed_url(path, SIGNED_LINK_SECONDS)
        except Exception as e:
            traceback.print_exc()
            return err("502", f"Could not open the file: {e}")
        url = (signed.get("signedURL") or signed.get("signedUrl")) if isinstance(signed, dict) else None
        if not url:
            return err("502", "Could not open the file")
        if url.startswith("/"):  # some client versions return a path relative to Storage
            url = f"{self.supabase_url}/storage/v1{url}"
        return ok({"URL": url, "NAME": path.rsplit("/", 1)[-1].split("-", 2)[-1]})

    # ------------------------------------------------- instructor instructions
    @staticmethod
    def _private_dir(course_id, assignment_id):
        return f"{course_id}/private/{assignment_id}"

    def _instructions_path(self, assignment):
        """Storage path of the assignment's newest instructor-instructions file, or None."""
        aid = assignment[ASSIGNMENT_ID]
        if aid not in self._private_cache:
            folder = self._private_dir(assignment[ASSIGNMENT_COURSE_ID], aid)
            try:
                names = [f["name"] for f in self._storage().list(folder, {"limit": 100})
                         if "-instructions-" in str(f.get("name")) and not f["name"].endswith(".txt")]
            except Exception as e:
                print(f"Could not list {folder}: {e}")
                return None  # not cached: try again next time
            self._private_cache[aid] = f"{folder}/{max(names)}" if names else None  # names start with the time
        return self._private_cache[aid]

    def with_instructions_or_private(self, course_id):
        """Ids of the course's assignments that have any private file (instructions or config)."""
        try:
            entries = self._storage().list(f"{course_id}/private", {"limit": 1000})
        except Exception as e:
            print(f"Could not list {course_id}/private: {e}")
            return set()
        return {int(f["name"]) for f in entries if str(f.get("name", "")).isdigit()}

    def with_instructions(self, course_id):
        """Ids of the course's assignments that have instructor instructions (teacher dashboard)."""
        return {aid for aid in self.with_instructions_or_private(course_id)
                if self._instructions_path({ASSIGNMENT_ID: aid, ASSIGNMENT_COURSE_ID: course_id})}

    def config(self, assignment):
        """The assignment's config (assignment-config/1.0) as a dict, or None. Teacher/server only."""
        aid = assignment[ASSIGNMENT_ID]
        if aid not in self._config_cache:
            folder = self._private_dir(assignment[ASSIGNMENT_COURSE_ID], aid)
            try:
                names = [f["name"] for f in self._storage().list(folder, {"limit": 100})
                         if str(f.get("name", "")).endswith("-config.json")]
                cfg = json.loads(self._storage().download(f"{folder}/{max(names)}").decode("utf-8-sig")) if names else None
            except Exception as e:
                print(f"Could not read the config for assignment {aid}: {e}")
                return None  # not cached: try again next time
            self._config_cache[aid] = cfg
        return self._config_cache[aid]

    # ------------------------------------------------- Path B settings (Step 4)
    SETTINGS_SUFFIX = "-pathb-settings.json"

    def settings(self, assignment):
        """The instructor's saved Path B settings ({} if none), stored next to the config as
        <course>/private/<assignment>/<time>-pathb-settings.json. They override the config's policy
        block without changing the config (so the assignment version and test suite stay the same)."""
        aid = assignment[ASSIGNMENT_ID]
        if aid not in self._settings_cache:
            folder = self._private_dir(assignment[ASSIGNMENT_COURSE_ID], aid)
            try:
                names = [f["name"] for f in self._storage().list(folder, {"limit": 100})
                         if str(f.get("name", "")).endswith(self.SETTINGS_SUFFIX)]
                saved = json.loads(self._storage().download(f"{folder}/{max(names)}").decode("utf-8-sig")) if names else {}
            except Exception as e:
                print(f"Could not read the Path B settings for assignment {aid}: {e}")
                return {}  # not cached: try again next time
            self._settings_cache[aid] = saved if isinstance(saved, dict) else {}
        return self._settings_cache[aid]

    def save_settings(self, assignment, settings):
        """Writes a new settings file (earlier ones are kept as history). Raises on a storage error."""
        aid = assignment[ASSIGNMENT_ID]
        path = (f"{self._private_dir(assignment[ASSIGNMENT_COURSE_ID], aid)}/"
                f"{time.strftime('%Y%m%d%H%M%S')}-{int(time.time() * 1000) % 1000:03d}{self.SETTINGS_SUFFIX}")
        self._storage().upload(path, json.dumps(settings).encode("utf-8"), {"content-type": "application/json"})
        self._settings_cache[aid] = dict(settings)

    def with_configs(self, course_id):
        """Ids of the course's assignments that have a config (test suite)."""
        out = set()
        for aid in self.with_instructions_or_private(course_id):
            folder = f"{course_id}/private/{aid}"
            try:
                if any(str(f.get("name", "")).endswith("-config.json") for f in self._storage().list(folder, {"limit": 100})):
                    out.add(aid)
            except Exception as e:
                print(f"Could not list {folder}: {e}")
        return out

    def instructions_text(self, assignment):
        """Text of the instructor instructions, for the PRIVATE Path B check only; None if there are none."""
        path = self._instructions_path(assignment)
        return self._text(self.link_prefix + path) if path else None

    # -------------------------------------------------------- text for the AI
    def _text(self, link):
        path = self._path_of(link)
        if path is None:
            return None
        if path not in self._text_cache:
            try:
                raw = self._storage().download(path + ".txt")
                self._text_cache[path] = raw.decode("utf-8", errors="replace")
            except Exception as e:
                # no .txt (nothing readable in the file) or Storage unreachable; remembered
                # until the server restarts so every chat message doesn't retry it
                print(f"No assignment text for {path}: {e}")
                self._text_cache[path] = None
        text = self._text_cache[path]
        if text is not None and len(text) > MAX_TEXT_CHARS:
            text = text[:MAX_TEXT_CHARS] + "\n..[truncated]"
        return text

    def assignment_texts(self, assignment):
        """(assignment file text, rubric text) for the AI tutor; either may be None."""
        return self._text(assignment.get(ASSIGNMENT_RESOURCE_LINK)), self._text(assignment.get(ASSIGNMENT_RUBRIK))
