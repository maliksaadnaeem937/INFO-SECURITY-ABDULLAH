# Student Attendance System

The app uses Next.js for the web interface, FastAPI for the API, and SQLite for storage. Docker Compose runs the frontend and backend in one dedicated container. The frontend proxies API requests to the backend over the container's loopback interface.

## Start with Docker Desktop

Run these commands from this project folder.

```powershell
docker compose up --build -d --wait
docker compose ps
```

Open [Student Attendance](http://127.0.0.1:3100). Use **Teacher demo** or **Student demo** to fill a form, then select **Sign in**.

| Role | Username | Password |
| --- | --- | --- |
| Teacher | teacher | AttendanceDemo2026! |
| Student | student | AttendanceDemo2026! |

As the teacher, choose a class and date, mark a student Present or Absent, then save. The **Audit log** shows the actor, student, date, timestamp, and status change. For changes you want to see as the demo student, mark Alex Morgan. That student can view their own history.

SQLite and the attendance signing key live in the `student-attendance_attendance-data` volume. `docker compose down` stops the app and preserves the volume.

## Source

- `frontend/` contains the Next.js interface and same-origin API proxy.
- `backend/` contains the FastAPI endpoints, database schema, demo seed, and integrity validation.
- `Dockerfile.dev` defines the isolated development environment used to build the app.
- `Dockerfile` and `compose.yaml` define the runnable application container.

The included configuration is for a local demo on HTTP with seeded accounts. The application uses hashed passwords, expiring server-side sessions, and per-class permissions. It signs attendance records with HMAC-SHA-256 and stores edits and audit entries in the same SQLite transaction. Integrity checks cover attendance row contents when the signing key remains trusted. Back up the SQLite data and key together.

## Video walkthrough

[Download the captioned MP4](Student_Attendance_Security_Walkthrough.mp4) to see the teacher and student workflows and the five information security requirements.
