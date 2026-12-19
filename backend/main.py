import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

DATA = Path(os.getenv("ATTENDANCE_DATA", "/data"))
COOKIE = "attendance_session"
SESSION_SECONDS = 8 * 60 * 60
DEMO = os.getenv("ATTENDANCE_DEMO") == "1"
SECURE_COOKIE = os.getenv("ATTENDANCE_SECURE_COOKIE") == "1"
Status = Literal["present", "absent"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL, role TEXT NOT NULL CHECK (role IN ('teacher', 'student')),
    password TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS classes (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, teacher_id INTEGER NOT NULL REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS enrollment (
    class_id INTEGER NOT NULL REFERENCES classes(id), student_id INTEGER NOT NULL REFERENCES users(id),
    PRIMARY KEY (class_id, student_id)
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS attendance (
    class_id INTEGER NOT NULL, student_id INTEGER NOT NULL, day TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('present', 'absent')),
    updated_by INTEGER NOT NULL REFERENCES users(id), updated_at TEXT NOT NULL, signature TEXT NOT NULL,
    PRIMARY KEY (class_id, student_id, day),
    FOREIGN KEY (class_id, student_id) REFERENCES enrollment(class_id, student_id)
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, class_id INTEGER NOT NULL, student_id INTEGER NOT NULL, day TEXT NOT NULL,
    old_status TEXT, new_status TEXT NOT NULL, actor_id INTEGER NOT NULL REFERENCES users(id),
    changed_at TEXT NOT NULL,
    FOREIGN KEY (class_id, student_id, day) REFERENCES attendance(class_id, student_id, day)
);
"""


@contextmanager
def database():
    connection = sqlite3.connect(DATA / "attendance.sqlite3", timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection
    finally:
        connection.close()


def password_hash(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return f"{salt}:{digest.hex()}"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def seed_demo(db):
    if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return
    db.executemany(
        "INSERT INTO users (id, username, name, role, password) VALUES (?, ?, ?, ?, ?)",
        [(uid, username, name, role, password_hash("AttendanceDemo2026!"))
         for uid, username, name, role in [
            (1, "teacher", "Maya Chen", "teacher"),
            (2, "student", "Alex Morgan", "student"),
            (3, "jordan", "Jordan Lee", "student"),
            (4, "sam", "Sam Rivera", "student"),
            (5, "teacher2", "Taylor Brooks", "teacher"),
         ]],
    )
    db.executemany("INSERT INTO classes VALUES (?, ?, ?)", [
        (1, "Information Security", 1), (2, "Database Systems", 1), (3, "Computer Networks", 5),
    ])
    db.executemany("INSERT INTO enrollment VALUES (?, ?)", [
        (1, 2), (1, 3), (1, 4), (2, 2), (2, 4), (3, 3),
    ])


@asynccontextmanager
async def lifespan(app: FastAPI):
    DATA.mkdir(parents=True, exist_ok=True)
    key_file = DATA / "attendance-hmac.key"
    if not key_file.exists():
        with key_file.open("xb") as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(secrets.token_bytes(32))
    app.state.signing_key = key_file.read_bytes()
    if len(app.state.signing_key) != 32:
        raise RuntimeError("The attendance signing key must be 32 bytes.")
    with database() as db:
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript(SCHEMA)
        if DEMO:
            seed_demo(db)
    yield


app = FastAPI(title="Student Attendance API", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def protect_mutations(request: Request, call_next):
    if request.method in {"POST", "PUT", "DELETE", "PATCH"}:
        if request.headers.get("x-attendance-request") != "1":
            return JSONResponse({"detail": "Missing attendance request header."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class Mark(BaseModel):
    student_id: int
    status: Status


class SaveAttendance(BaseModel):
    records: list[Mark] = Field(min_length=1, max_length=200)


def current_user(request: Request, db, role: str | None = None):
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in to continue.")
    user = db.execute(
        """SELECT users.id, users.name, users.username, users.role
        FROM sessions JOIN users ON users.id = sessions.user_id
        WHERE token_hash = ? AND expires_at > ?""",
        (token_hash(token), int(time.time())),
    ).fetchone()
    if user is None:
        raise HTTPException(401, "Your session expired. Sign in again.")
    if role and user["role"] != role:
        raise HTTPException(403, "Your role cannot access this page.")
    return user


def teacher_class(db, class_id: int, user_id: int):
    row = db.execute(
        "SELECT id, name FROM classes WHERE id = ? AND teacher_id = ?", (class_id, user_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Class not found.")
    return row


def signature(request: Request, class_id, student_id, day, status, updated_by, updated_at):
    data = json.dumps([class_id, student_id, day, status, updated_by, updated_at], separators=(",", ":"))
    return hmac.digest(request.app.state.signing_key, data.encode(), "sha256").hex()


def integrity(request: Request, record) -> bool:
    expected = signature(
        request, record["class_id"], record["student_id"], record["day"],
        record["status"], record["updated_by"], record["updated_at"],
    )
    stored = record["signature"]
    return isinstance(stored, str) and stored.isascii() and hmac.compare_digest(stored, expected)


@app.get("/api/health")
def health():
    with database() as db:
        db.execute("SELECT 1").fetchone()
    return {"status": "ok"}


@app.get("/api/config")
def config():
    return {"demo": DEMO}


@app.post("/api/login")
def login(request: Request, data: Login, response: Response):
    with database() as db:
        user = db.execute(
            "SELECT id, name, role, username, password FROM users WHERE username = ?",
            (data.username.strip().lower(),),
        ).fetchone()
        salt = user["password"].split(":")[0] if user else "0" * 32
        candidate = password_hash(data.password, salt)
        if user is None or not hmac.compare_digest(candidate, user["password"]):
            raise HTTPException(401, "Invalid username or password.")
        now = int(time.time())
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        old_token = request.cookies.get(COOKIE)
        if old_token:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(old_token),))
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token_hash(token), user["id"], now + SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, secure=SECURE_COOKIE, samesite="strict")
    return {key: user[key] for key in ("id", "name", "role", "username")}


@app.post("/api/logout", status_code=204)
def logout(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        with database() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, httponly=True, secure=SECURE_COOKIE, samesite="strict")
    return response


@app.get("/api/me")
def me(request: Request):
    with database() as db:
        return dict(current_user(request, db))


@app.get("/api/classes")
def classes(request: Request):
    with database() as db:
        user = current_user(request, db, "teacher")
        return [dict(row) for row in db.execute(
            """SELECT c.id, c.name, COUNT(e.student_id) AS student_count FROM classes c
            LEFT JOIN enrollment e ON e.class_id = c.id
            WHERE c.teacher_id = ? GROUP BY c.id ORDER BY c.name""", (user["id"],),
        )]


@app.get("/api/classes/{class_id}/attendance")
def roster(request: Request, class_id: int, day: date):
    with database() as db:
        user = current_user(request, db, "teacher")
        teacher_class(db, class_id, user["id"])
        return [
            {"id": row["student_id"], "name": row["name"], "status": row["status"],
             "verified": None if row["status"] is None else integrity(request, row)}
            for row in db.execute(
                """SELECT e.class_id, e.student_id, u.name, a.day, a.status, a.updated_by, a.updated_at, a.signature
                FROM enrollment e JOIN users u ON u.id = e.student_id
                LEFT JOIN attendance a ON a.class_id = e.class_id AND a.student_id = e.student_id AND a.day = ?
                WHERE e.class_id = ? ORDER BY u.name""", (day.isoformat(), class_id),
            )
        ]


@app.put("/api/classes/{class_id}/attendance")
def save_attendance(request: Request, class_id: int, day: date, payload: SaveAttendance):
    if len({mark.student_id for mark in payload.records}) != len(payload.records):
        raise HTTPException(422, "A student can appear only once.")
    day_string = day.isoformat()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        teacher = current_user(request, db, "teacher")
        teacher_class(db, class_id, teacher["id"])
        enrolled = {row["student_id"] for row in db.execute(
            "SELECT student_id FROM enrollment WHERE class_id = ?", (class_id,),
        )}
        if any(mark.student_id not in enrolled for mark in payload.records):
            raise HTTPException(422, "Every marked student must belong to this class.")
        changed_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        changed = 0
        for mark in payload.records:
            key = (class_id, mark.student_id, day_string)
            current = db.execute(
                "SELECT * FROM attendance WHERE class_id = ? AND student_id = ? AND day = ?", key,
            ).fetchone()
            if current and not integrity(request, current):
                raise HTTPException(409, "Integrity check failed. The attendance changes were not saved.")
            previous = current["status"] if current else None
            if previous == mark.status:
                continue
            signed = signature(request, *key, mark.status, teacher["id"], changed_at)
            db.execute(
                """INSERT INTO attendance VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (class_id, student_id, day) DO UPDATE SET status = excluded.status,
                updated_by = excluded.updated_by, updated_at = excluded.updated_at, signature = excluded.signature""",
                (*key, mark.status, teacher["id"], changed_at, signed),
            )
            db.execute(
                """INSERT INTO audit (class_id, student_id, day, old_status, new_status, actor_id, changed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (*key, previous, mark.status, teacher["id"], changed_at),
            )
            changed += 1
        return {"changed": changed}


@app.get("/api/classes/{class_id}/audit")
def audit(class_id: int, request: Request):
    with database() as db:
        teacher = current_user(request, db, "teacher")
        teacher_class(db, class_id, teacher["id"])
        return [dict(row) for row in db.execute(
            """SELECT a.id, a.day, a.old_status, a.new_status, a.changed_at, s.name AS student, t.name AS actor
            FROM audit a JOIN users s ON s.id = a.student_id JOIN users t ON t.id = a.actor_id
            WHERE a.class_id = ? ORDER BY a.id DESC LIMIT 100""", (class_id,),
        )]


@app.get("/api/my-attendance")
def history(request: Request):
    with database() as db:
        user = current_user(request, db, "student")
        return [
            {"class_id": row["class_id"], "class_name": row["class_name"], "day": row["day"],
             "status": row["status"], "verified": integrity(request, row)}
            for row in db.execute(
                """SELECT a.*, c.name AS class_name FROM attendance a
                JOIN enrollment e ON e.class_id = a.class_id AND e.student_id = a.student_id
                JOIN classes c ON c.id = a.class_id
                WHERE a.student_id = ? ORDER BY a.day DESC, c.name""", (user["id"],),
            )
        ]
