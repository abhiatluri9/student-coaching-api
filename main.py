
import json
import copy
import re
import shutil
from pathlib import Path
from datetime import datetime, date

from fastapi import FastAPI

app = FastAPI(title="Alcovia Tool Service")

# --------------------------------------------------
# FILE PATHS
# --------------------------------------------------

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
LOG_FILE = BASE_DIR / "actions_log.jsonl"
ORIGINAL_SESSIONS_FILE = DATA_DIR / "sessions_original.json"


def load_json(filename):
    with open(DATA_DIR / filename, "r", encoding="utf-8") as file:
        return json.load(file)


def save_json(filename, data):
    with open(DATA_DIR / filename, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)


# Preserve the original sessions for reset after server restarts.
if not ORIGINAL_SESSIONS_FILE.exists():
    shutil.copy2(DATA_DIR / "sessions.json", ORIGINAL_SESSIONS_FILE)


# --------------------------------------------------
# LOAD DATA
# --------------------------------------------------

DATA = {
    "students": load_json("students.json"),
    "parents": load_json("parents.json"),
    "coaches": load_json("coaches.json"),
    "roadmaps": load_json("roadmaps.json"),
    "sessions": load_json("sessions.json"),
    "progress_logs": load_json("progress_logs.json"),
    "faqs": load_json("faqs.json"),
    "meta": load_json("meta.json")
}

ORIGINAL_DATA = copy.deepcopy(DATA)
ORIGINAL_DATA["sessions"] = load_json("sessions_original.json")


# --------------------------------------------------
# COMMON FUNCTIONS
# --------------------------------------------------

def success(data):
    return {
        "ok": True,
        "data": data
    }


def error(code, message):
    return {
        "ok": False,
        "error": {
            "code": code,
            "message": message
        }
    }


def get_now():
    return datetime.fromisoformat(DATA["meta"]["now"])


def parse_datetime(value):
    try:
        result = datetime.fromisoformat(value)

        if result.tzinfo is None:
            return None

        return result

    except (ValueError, TypeError):
        return None


def get_caller(caller_id, role):

    if role == "teen":
        return next(
            (x for x in DATA["students"]
             if x["student_id"] == caller_id),
            None
        )

    if role == "parent":
        return next(
            (x for x in DATA["parents"]
             if x["parent_id"] == caller_id),
            None
        )

    if role == "coach":
        return next(
            (x for x in DATA["coaches"]
             if x["coach_id"] == caller_id),
            None
        )

    return None


def get_student(student_id):
    return next(
        (x for x in DATA["students"]
         if x["student_id"] == student_id),
        None
    )


def can_access(caller_id, role, student_id):

    if role == "teen":
        return caller_id == student_id

    if role == "parent":
        parent = get_caller(caller_id, role)

        return (
            parent is not None
            and student_id in parent["student_ids"]
        )

    if role == "coach":
        coach = get_caller(caller_id, role)

        return (
            coach is not None
            and student_id in coach["student_ids"]
        )

    return False


def check_access(caller_id, role, student_id):

    student = get_student(student_id)

    if student is None:
        return None, error(
            "not_found",
            "Student not found."
        )

    if not can_access(caller_id, role, student_id):
        return None, error(
            "forbidden",
            "You are not allowed to access this student."
        )

    return student, None


def log_action(action):

    with open(LOG_FILE, "a", encoding="utf-8") as file:
        file.write(
            json.dumps(action, ensure_ascii=False) + "\n"
        )


def generate_id(prefix, action_type):

    count = 0

    if LOG_FILE.exists():

        with open(LOG_FILE, "r", encoding="utf-8") as file:

            for line in file:

                try:
                    item = json.loads(line)

                    if item.get("type") == action_type:
                        count += 1

                except json.JSONDecodeError:
                    continue

    return f"{prefix}-{count + 1:04d}"


def validate_args(args, allowed_fields):

    unknown = set(args.keys()) - set(allowed_fields)

    if unknown:
        return error(
            "invalid_request",
            "Unknown argument(s): " + ", ".join(sorted(unknown))
        )

    return None


# --------------------------------------------------
# TOOL 1: LIST STUDENTS
# --------------------------------------------------

def list_students(caller_id, role, args):

    validation = validate_args(args, ["name"])

    if validation:
        return validation

    name = args.get("name", "")

    if not isinstance(name, str):
        return error(
            "invalid_request",
            "Name must be a string."
        )

    caller = get_caller(caller_id, role)

    if role == "teen":
        student_ids = [caller_id]

    elif role == "parent":
        student_ids = caller["student_ids"]

    elif role == "coach":
        student_ids = caller["student_ids"]

    else:
        return error("forbidden", "Invalid role.")

    results = []

    for student_id in student_ids:

        student = get_student(student_id)

        if student and name.casefold() in student["name"].casefold():

            results.append({
                "student_id": student["student_id"],
                "name": student["name"],
                "grade": student["grade"],
                "coach_id": student["coach_id"],
                "status": student["status"]
            })

    return success({
        "students": results
    })


# --------------------------------------------------
# TOOL 2: GET ROADMAP
# --------------------------------------------------

def get_roadmap(caller_id, role, args):

    validation = validate_args(args, ["student_id"])

    if validation:
        return validation

    student_id = args.get("student_id")

    if not isinstance(student_id, str) or not student_id:
        return error(
            "invalid_request",
            "student_id is required."
        )

    _, err = check_access(caller_id, role, student_id)

    if err:
        return err

    roadmap = next(
        (x for x in DATA["roadmaps"]
         if x["student_id"] == student_id),
        None
    )

    if roadmap is None:
        return error(
            "not_found",
            "Roadmap not found."
        )

    return success(roadmap)


# --------------------------------------------------
# TOOL 3: LIST SESSIONS
# --------------------------------------------------

def list_sessions(caller_id, role, args):

    validation = validate_args(
        args,
        ["student_id", "filter", "status"]
    )

    if validation:
        return validation

    student_id = args.get("student_id")

    # Accept both filter and status.
    status = args.get("filter", args.get("status"))

    if not isinstance(student_id, str) or not student_id:
        return error(
            "invalid_request",
            "student_id is required."
        )

    if status not in (None, "upcoming", "past"):
        return error(
            "invalid_request",
            "Filter must be upcoming or past."
        )

    _, err = check_access(caller_id, role, student_id)

    if err:
        return err

    results = []

    for session in DATA["sessions"]:

        if session["student_id"] != student_id:
            continue

        start = parse_datetime(session["start"])

        if start is None:
            continue

        if status == "upcoming":

            if (
                session["status"] != "scheduled"
                or start <= get_now()
            ):
                continue

        elif status == "past":

            if not (
                start <= get_now()
                or session["status"] in ("completed", "cancelled")
            ):
                continue

        results.append({
            "session_id": session["session_id"],
            "student_id": session["student_id"],
            "type": session["type"],
            "mentor_name": session["mentor_name"],
            "start": session["start"],
            "duration_min": session["duration_min"],
            "status": session["status"],
            "summary": session.get("summary_for_family") or None
        })

    results.sort(key=lambda x: x["start"])

    return success({
        "sessions": results
    })


# --------------------------------------------------
# TOOL 4: GET PROGRESS
# --------------------------------------------------

def get_progress(caller_id, role, args):

    validation = validate_args(
        args,
        ["student_id", "from", "to"]
    )

    if validation:
        return validation

    student_id = args.get("student_id")
    from_date = args.get("from")
    to_date = args.get("to")

    if not isinstance(student_id, str) or not student_id:
        return error(
            "invalid_request",
            "student_id is required."
        )

    try:
        start = date.fromisoformat(from_date) if from_date else None
        end = date.fromisoformat(to_date) if to_date else None

    except (ValueError, TypeError):
        return error(
            "invalid_request",
            "Dates must use YYYY-MM-DD."
        )

    if start and end and start > end:
        return error(
            "invalid_request",
            "Invalid date range."
        )

    _, err = check_access(caller_id, role, student_id)

    if err:
        return err

    results = []

    for entry in DATA["progress_logs"]:

        if entry["student_id"] != student_id:
            continue

        entry_date = date.fromisoformat(entry["date"])

        if start and entry_date < start:
            continue

        if end and entry_date > end:
            continue

        results.append({
            "log_id": entry["log_id"],
            "student_id": entry["student_id"],
            "date": entry["date"],
            "text": entry["text"]
        })

    results.sort(key=lambda x: x["date"])

    return success({
        "entries": results
    })


# --------------------------------------------------
# TOOL 5: SEARCH FAQS
# --------------------------------------------------

def search_faqs(caller_id, role, args):

    validation = validate_args(args, ["query"])

    if validation:
        return validation

    query = args.get("query")

    if not isinstance(query, str) or not query.strip():
        return error(
            "invalid_request",
            "Search query is required."
        )

    query_words = set(
        re.findall(r"[a-z0-9]+", query.lower())
    )

    matches = []

    for faq in DATA["faqs"]:

        if faq["audience"] == "internal" and role != "coach":
            continue

        question_words = set(
            re.findall(r"[a-z0-9]+", faq["question"].lower())
        )

        answer_words = set(
            re.findall(r"[a-z0-9]+", faq["answer"].lower())
        )

        score = (
            3 * len(query_words & question_words)
            + len(query_words & answer_words)
        )

        if score > 0:
            matches.append((score, faq))

    matches.sort(key=lambda x: x[0], reverse=True)

    results = []

    for score, faq in matches:

        results.append({
            "faq_id": faq["faq_id"],
            "question": faq["question"],
            "answer": faq["answer"],
            "updated_at": faq["updated_at"]
        })

    return success({
        "results": results
    })


# --------------------------------------------------
# TOOL 6: RESCHEDULE SESSION
# --------------------------------------------------

def reschedule_session(caller_id, role, args):

    validation = validate_args(
        args,
        ["session_id", "new_start", "new_datetime"]
    )

    if validation:
        return validation

    session_id = args.get("session_id")

    # Accept both argument names.
    new_datetime = args.get(
        "new_start",
        args.get("new_datetime")
    )

    if not isinstance(session_id, str) or not session_id:
        return error(
            "invalid_request",
            "session_id is required."
        )

    if not isinstance(new_datetime, str) or not new_datetime:
        return error(
            "invalid_request",
            "new_start is required."
        )

    new_start = parse_datetime(new_datetime)

    if new_start is None:
        return error(
            "invalid_request",
            "Use a timezone-aware ISO 8601 datetime."
        )

    session = next(
        (x for x in DATA["sessions"]
         if x["session_id"] == session_id),
        None
    )

    if session is None:
        return error(
            "not_found",
            "Session not found."
        )

    student_id = session["student_id"]

    _, err = check_access(caller_id, role, student_id)

    if err:
        return err

    if session["status"] != "scheduled":
        return error(
            "invalid_request",
            "Only scheduled sessions can be rescheduled."
        )

    if new_start <= get_now():
        return error(
            "invalid_request",
            "New time must be in the future."
        )

    new_end = (
        new_start.timestamp()
        + session["duration_min"] * 60
    )

    # Check for overlapping sessions belonging to this student.
    for other in DATA["sessions"]:

        if other["session_id"] == session_id:
            continue

        if other["student_id"] != student_id:
            continue

        if other["status"] != "scheduled":
            continue

        other_start = parse_datetime(other["start"])

        if other_start is None:
            continue

        other_end = (
            other_start.timestamp()
            + other["duration_min"] * 60
        )

        if (
            new_start.timestamp() < other_end
            and new_end > other_start.timestamp()
        ):
            return error(
                "invalid_request",
                "Another session already exists at this time."
            )

    old_datetime = session["start"]

    session["start"] = new_datetime

    # Save updated sessions to JSON.
    save_json("sessions.json", DATA["sessions"])

    log_action({
        "type": "reschedule_session",
        "caller_id": caller_id,
        "session_id": session_id,
        "old_datetime": old_datetime,
        "new_datetime": new_datetime,
        "created_at": DATA["meta"]["now"]
    })

    return success({
        "session": {
            "session_id": session["session_id"],
            "student_id": session["student_id"],
            "type": session["type"],
            "mentor_name": session["mentor_name"],
            "start": session["start"],
            "duration_min": session["duration_min"],
            "status": session["status"],
            "summary": session.get("summary_for_family") or None
        }
    })


# --------------------------------------------------
# TOOL 7: ESCALATE TO COACH
# --------------------------------------------------

def escalate_to_coach(caller_id, role, args):

    validation = validate_args(
        args,
        ["student_id", "reason", "summary"]
    )

    if validation:
        return validation

    student_id = args.get("student_id")
    reason = args.get("reason")
    summary = args.get("summary")

    if not all(
        isinstance(x, str) and x.strip()
        for x in (student_id, reason, summary)
    ):
        return error(
            "invalid_request",
            "student_id, reason and summary are required."
        )

    student, err = check_access(caller_id, role, student_id)

    if err:
        return err

    task = {
        "task_id": generate_id("T", "escalate_to_coach"),
        "student_id": student_id,
        "coach_id": student["coach_id"],
        "reason": reason
    }

    log_action({
        "type": "escalate_to_coach",
        "caller_id": caller_id,
        "task": task,
        "summary": summary,
        "created_at": DATA["meta"]["now"]
    })

    return success({
        "task": task
    })


# --------------------------------------------------
# TOOL 8: LOG FEEDBACK
# --------------------------------------------------

def log_feedback(caller_id, role, args):

    validation = validate_args(
        args,
        ["student_id", "text"]
    )

    if validation:
        return validation

    student_id = args.get("student_id")
    feedback_text = args.get("text")

    if not isinstance(student_id, str) or not student_id:
        return error(
            "invalid_request",
            "student_id is required."
        )

    if not isinstance(feedback_text, str) or not feedback_text.strip():
        return error(
            "invalid_request",
            "Feedback text is required."
        )

    _, err = check_access(caller_id, role, student_id)

    if err:
        return err

    feedback = {
        "feedback_id": generate_id("FB", "log_feedback"),
        "student_id": student_id
    }

    log_action({
        "type": "log_feedback",
        "caller_id": caller_id,
        "feedback": feedback,
        "text": feedback_text,
        "created_at": DATA["meta"]["now"]
    })

    return success({
        "feedback": feedback
    })


# --------------------------------------------------
# TOOL DESCRIPTIONS
# --------------------------------------------------

TOOLS = [

    {
        "name": "list_students",
        "description": "List students accessible to the caller.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string"}
            },
            "additionalProperties": False
        }
    },

    {
        "name": "get_roadmap",
        "description": "Get a student's roadmap.",
        "parameters": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"}
            },
            "required": ["student_id"],
            "additionalProperties": False
        }
    },

    {
        "name": "list_sessions",
        "description": "List a student's sessions.",
        "parameters": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"},
                "filter": {
                    "type": "string",
                    "enum": ["upcoming", "past"]
                }
            },
            "required": ["student_id"],
            "additionalProperties": False
        }
    },

    {
        "name": "get_progress",
        "description": "Get progress logs with optional date filters.",
        "parameters": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"},
                "from": {"type": "string"},
                "to": {"type": "string"}
            },
            "required": ["student_id"],
            "additionalProperties": False
        }
    },

    {
        "name": "search_faqs",
        "description": "Search FAQs using a natural-language query.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"}
            },
            "required": ["query"],
            "additionalProperties": False
        }
    },

    {
        "name": "reschedule_session",
        "description": "Reschedule a scheduled session.",
        "parameters": {
            "type": "object",
            "properties": {
                "session_id": {"type": "string"},
                "new_start": {"type": "string"}
            },
            "required": ["session_id", "new_start"],
            "additionalProperties": False
        }
    },

    {
        "name": "escalate_to_coach",
        "description": "Create an escalation task for the assigned coach.",
        "parameters": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"},
                "reason": {"type": "string"},
                "summary": {"type": "string"}
            },
            "required": ["student_id", "reason", "summary"],
            "additionalProperties": False
        }
    },

    {
        "name": "log_feedback",
        "description": "Record feedback for a student.",
        "parameters": {
            "type": "object",
            "properties": {
                "student_id": {"type": "string"},
                "text": {"type": "string"}
            },
            "required": ["student_id", "text"],
            "additionalProperties": False
        }
    }

]


# --------------------------------------------------
# TOOL FUNCTION MAPPING
# --------------------------------------------------

TOOL_FUNCTIONS = {
    "list_students": list_students,
    "get_roadmap": get_roadmap,
    "list_sessions": list_sessions,
    "get_progress": get_progress,
    "search_faqs": search_faqs,
    "reschedule_session": reschedule_session,
    "escalate_to_coach": escalate_to_coach,
    "log_feedback": log_feedback
}


# --------------------------------------------------
# API ROUTES
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "message": "Alcovia Tool Service is running"
    }


@app.get("/tools")
def get_tools():
    return TOOLS


@app.post("/tools/{tool_name}")
def call_tool(tool_name: str, body: dict):

    if tool_name not in TOOL_FUNCTIONS:
        return error(
            "not_found",
            "Tool not found."
        )

    if not isinstance(body, dict):
        return error(
            "invalid_request",
            "Request body must be an object."
        )

    caller_id = body.get("caller_id")
    role = body.get("role")
    args = body.get("args", {})

    if role not in ("teen", "parent", "coach"):
        return error(
            "invalid_request",
            "Invalid role."
        )

    if not isinstance(caller_id, str) or not caller_id:
        return error(
            "invalid_request",
            "caller_id is required."
        )

    if not isinstance(args, dict):
        return error(
            "invalid_request",
            "args must be an object."
        )

    if get_caller(caller_id, role) is None:
        return error(
            "forbidden",
            "Caller does not exist for the supplied role."
        )

    try:
        return TOOL_FUNCTIONS[tool_name](
            caller_id,
            role,
            args
        )

    except Exception:
        return error(
            "invalid_request",
            "Could not process the request."
        )


@app.post("/reset")
def reset():

    global DATA

    DATA = copy.deepcopy(ORIGINAL_DATA)

    # Restore original sessions in memory and on disk.
    save_json("sessions.json", DATA["sessions"])

    # Clear action history.
    if LOG_FILE.exists():
        LOG_FILE.unlink()

    return success({
        "message": "Data reset successfully."
    })
