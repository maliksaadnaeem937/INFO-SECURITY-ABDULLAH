"use client";

import { useCallback, useEffect, useState } from "react";

async function api(path, options = {}) {
  const response = await fetch("/api/" + path, {
    cache: "no-store",
    ...options,
    headers: { "Content-Type": "application/json", "X-Attendance-Request": "1" },
  });
  if (response.status === 204) return null;
  const body = await response.json();
  if (!response.ok) {
    const error = new Error(typeof body.detail === "string" ? body.detail : "Check your input and try again.");
    error.status = response.status;
    throw error;
  }
  return body;
}

function today() {
  const now = new Date();
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()]
    .map((part) => String(part).padStart(2, "0")).join("-");
}

function formatDay(value) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" })
    .format(new Date(value + "T00:00:00Z"));
}

function Status({ value, verified = true }) {
  if (verified === false) return <span className="pill flagged">Integrity issue</span>;
  if (!value) return <span className="pill">Unmarked</span>;
  return <span className={"pill " + value}>{value === "present" ? "Present" : "Absent"}</span>;
}

function Brand() {
  return <div className="brand"><span className="brand-icon" aria-hidden="true">✓</span> Student Attendance</div>;
}

function SignIn({ onSignIn }) {
  const [demo, setDemo] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { api("config").then((data) => setDemo(data.demo)).catch(() => {}); }, []);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      onSignIn(await api("login", { method: "POST", body: JSON.stringify({ username, password }) }));
    } catch (problem) {
      setError(problem.message);
    } finally {
      setBusy(false);
    }
  }

  function fillDemo(user) {
    setUsername(user);
    setPassword("AttendanceDemo2026!");
    setError("");
  }

  return <main className="login">
    <div className="login-panel">
      <Brand />
      <h1>Sign in</h1>
      <p className="muted">Open your class register or view your attendance history.</p>
      <form onSubmit={submit}>
        <label htmlFor="username">Username</label>
        <input id="username" value={username} onChange={(event) => setUsername(event.target.value)} autoComplete="username" required maxLength={64} />
        <label htmlFor="password">Password</label>
        <input id="password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} autoComplete="current-password" required maxLength={128} />
        {error && <p role="alert" className="error">{error}</p>}
        <button className="primary full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
      {demo && <div className="demo">
        <p className="muted">Try a demo account</p>
        <div className="actions">
          <button onClick={() => fillDemo("teacher")}>Teacher demo</button>
          <button onClick={() => fillDemo("student")}>Student demo</button>
        </div>
      </div>}
    </div>
  </main>;
}

function Dashboard({ user, onSignOut, onExpired }) {
  const teacher = user.role === "teacher";
  const [tab, setTab] = useState("register");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function report(problem) {
    if (problem.status === 401) onExpired();
    else setError(problem.message);
  }

  async function signOut() {
    setBusy(true);
    try {
      await api("logout", { method: "POST" });
      onSignOut();
    } catch (problem) {
      report(problem);
      setBusy(false);
    }
  }

  return <div className="dashboard">
    <aside className="sidebar">
      <Brand />
      <nav aria-label="Main navigation">
        {teacher ? <>
          <button aria-current={tab === "register" ? "page" : undefined} onClick={() => setTab("register")}>Class register</button>
          <button aria-current={tab === "audit" ? "page" : undefined} onClick={() => setTab("audit")}>Audit log</button>
        </> : <span aria-current="page">My attendance</span>}
      </nav>
      <div className="profile">
        <div className="avatar" aria-hidden="true">{user.name.split(" ").map((part) => part[0]).slice(0, 2).join("")}</div>
        <div><strong>{user.name}</strong><small>{teacher ? "Teacher" : "Student"}</small></div>
        <button disabled={busy} onClick={signOut}>Sign out</button>
      </div>
    </aside>
    <main className="main">
      {error && <p role="alert" className="error">{error}</p>}
      {teacher ? <Teacher tab={tab} onExpired={onExpired} /> : <Student onExpired={onExpired} />}
    </main>
  </div>;
}

function Teacher({ tab, onExpired }) {
  const [classes, setClasses] = useState(null);
  const [error, setError] = useState("");
  const [classId, setClassId] = useState("");
  const [day, setDay] = useState(today);
  const [saving, setSaving] = useState(false);
  const isAudit = tab === "audit";

  useEffect(() => {
    let active = true;
    api("classes").then((result) => {
      if (!active) return;
      setClasses(result);
      setClassId(String(result[0]?.id ?? ""));
    }).catch((problem) => {
      if (!active) return;
      if (problem.status === 401) onExpired();
      else setError(problem.message);
    });
    return () => { active = false; };
  }, [onExpired]);

  return <>
    <header className="section-header">
      <h1>{isAudit ? "Audit log" : "Class register"}</h1>
      <p>{isAudit ? "Review the 100 most recent attendance changes for a class." : "Choose a class and date to record attendance."}</p>
    </header>
    {error ? <p role="alert" className="error">{error}</p> : classes === null ? <p role="status">Loading classes…</p>
      : classes.length === 0 ? <p className="empty">You have no assigned classes.</p> : <>
        <div className="filters">
          <label>Class<select value={classId} onChange={(event) => setClassId(event.target.value)} disabled={saving}>
            {classes.map((entry) => <option key={entry.id} value={entry.id}>{entry.name}</option>)}
          </select></label>
          {!isAudit && <label>Date<input type="date" value={day} onChange={(event) => setDay(event.target.value)} disabled={saving} /></label>}
        </div>
        {isAudit ? <Audit key={classId} classId={classId} onExpired={onExpired} /> :
          day && <Register key={classId + "/" + day} classId={classId} day={day} saving={saving} setSaving={setSaving} onExpired={onExpired} />}
      </>}
  </>;
}

function useRecords(path, onExpired) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api(path).then((data) => { if (active) setRows(data); }).catch((problem) => {
      if (!active) return;
      if (problem.status === 401) onExpired();
      else setError(problem.message);
    });
    return () => { active = false; };
  }, [path, onExpired]);
  return { rows, setRows, error };
}

function Register({ classId, day, saving, setSaving, onExpired }) {
  const path = "classes/" + classId + "/attendance?day=" + encodeURIComponent(day);
  const { rows, setRows, error } = useRecords(path, onExpired);
  const [marks, setMarks] = useState({});
  const [feedback, setFeedback] = useState(null);
  const edits = (rows ?? []).filter((student) => marks[student.id] && marks[student.id] !== student.status);
  const statuses = (rows ?? []).map((student) => student.verified === false ? null : (marks[student.id] ?? student.status));

  async function save(event) {
    event.preventDefault();
    if (saving || !edits.length) return;
    setSaving(true);
    setFeedback(null);
    try {
      const result = await api(path, {
        method: "PUT",
        body: JSON.stringify({ records: edits.map((student) => ({ student_id: student.id, status: marks[student.id] })) }),
      });
      setRows(await api(path));
      setMarks({});
      setFeedback({ message: result.changed ? "Attendance saved." : "Attendance is up to date." });
    } catch (problem) {
      if (problem.status === 401) onExpired();
      else setFeedback({ error: true, message: problem.message });
    } finally {
      setSaving(false);
    }
  }

  if (error) return <p role="alert" className="error">{error}</p>;
  if (rows === null) return <p role="status">Loading roster…</p>;
  if (rows.length === 0) return <p className="empty">This class has no enrolled students.</p>;

  return <form className="panel" onSubmit={save}>
    <div className="panel-header">
      <div><h2>Student roster</h2><p className="muted">{formatDay(day)} · {rows.length} students</p></div>
      <div className="summary">
        <span>{statuses.filter((value) => value === "present").length} present</span>
        <span>{statuses.filter((value) => value === "absent").length} absent</span>
      </div>
    </div>
    <div className="table-wrap"><table>
      <thead><tr><th scope="col">Student</th><th scope="col">Recorded status</th><th scope="col">Mark attendance</th></tr></thead>
      <tbody>{rows.map((student) => <tr key={student.id}>
        <th scope="row">{student.name}</th>
        <td><Status value={student.status} verified={student.verified} /></td>
        <td><select aria-label={"Attendance for " + student.name} value={marks[student.id] ?? student.status ?? ""} disabled={saving || student.verified === false}
          onChange={(event) => {
            const value = event.target.value;
            setMarks((previous) => ({ ...previous, [student.id]: value }));
            setFeedback(null);
          }}>
          <option value="" disabled={student.status !== null}>Unmarked</option>
          <option value="present">Present</option><option value="absent">Absent</option>
        </select></td>
      </tr>)}</tbody>
    </table></div>
    <div className="panel-footer">
      <div role={feedback?.error ? "alert" : "status"} className={feedback?.error ? "error" : "muted"}>
        {feedback?.message ?? (edits.length ? edits.length + " unsaved " + (edits.length === 1 ? "change" : "changes") : "")}
      </div>
      <button className="primary" disabled={!edits.length || saving}>{saving ? "Saving…" : "Save attendance"}</button>
    </div>
  </form>;
}

function Audit({ classId, onExpired }) {
  const { rows, error } = useRecords("classes/" + classId + "/audit", onExpired);
  if (error) return <p role="alert" className="error">{error}</p>;
  if (rows === null) return <p role="status">Loading audit log…</p>;
  if (!rows.length) return <p className="empty">No attendance changes for this class yet.</p>;
  return <div className="panel table-wrap"><table>
    <thead><tr>{["Student", "Class date", "Previous", "New", "Changed by", "Changed at"].map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
    <tbody>{rows.map((row) => <tr key={row.id}>
      <th scope="row">{row.student}</th><td>{formatDay(row.day)}</td><td><Status value={row.old_status} /></td>
      <td><Status value={row.new_status} /></td><td>{row.actor}</td><td>{new Date(row.changed_at).toLocaleString()}</td>
    </tr>)}</tbody>
  </table></div>;
}

function Student({ onExpired }) {
  const { rows, error } = useRecords("my-attendance", onExpired);
  return <>
    <header className="section-header"><h1>My attendance</h1><p>Review your recorded attendance by class and date.</p></header>
    {error ? <p role="alert" className="error">{error}</p> : rows === null ? <p role="status">Loading attendance…</p>
      : !rows.length ? <p className="empty">Your teachers haven’t recorded attendance for you yet.</p>
      : <div className="panel table-wrap"><table>
        <thead><tr><th scope="col">Class</th><th scope="col">Date</th><th scope="col">Status</th></tr></thead>
        <tbody>{rows.map((row) => <tr key={row.class_id + "/" + row.day}>
          <th scope="row">{row.class_name}</th><td>{formatDay(row.day)}</td><td><Status value={row.status} verified={row.verified} /></td>
        </tr>)}</tbody>
      </table></div>}
  </>;
}

export default function Home() {
  const [user, setUser] = useState(undefined);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const onExpired = useCallback(() => setUser(null), []);
  useEffect(() => {
    let active = true;
    api("me").then((data) => { if (active) setUser(data); }).catch((problem) => {
      if (!active) return;
      if (problem.status === 401) setUser(null);
      else setError(problem.message);
    });
    return () => { active = false; };
  }, [attempt]);

  if (error) return <main className="login"><section className="login-panel">
    <Brand /><p role="alert" className="error">{error}</p>
    <button onClick={() => { setError(""); setAttempt((count) => count + 1); }}>Try again</button>
  </section></main>;
  if (user === undefined) return <main className="login"><p role="status">Loading Student Attendance…</p></main>;
  if (user === null) return <SignIn onSignIn={setUser} />;
  return <Dashboard user={user} onSignOut={onExpired} onExpired={onExpired} />;
}
