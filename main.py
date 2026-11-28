from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel
from typing import Optional, List
import sqlite3
import os

app = FastAPI(title="Task Tracker API")

# BEGIN auto-monitoring
import monitoring
monitoring.init_monitoring(app)

# BEGIN FastAPI monitoring endpoints

@app.get("/api/health", include_in_schema=False)
def monitoring_health_check():
    return {
        "status": "healthy",
        "service": "task-tracker"
    }

@app.get("/metrics", include_in_schema=False)
def monitoring_metrics_endpoint():
    return PlainTextResponse(
        monitoring.generate_metrics(),
        media_type="text/plain; version=0.0.4; charset=utf-8"
    )

# END FastAPI monitoring endpoints

# END auto-monitoring

DB_PATH = os.getenv("DB_PATH", "/data/tasks.db")

def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'medium',
            completed BOOLEAN NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()

init_db()

class TaskCreate(BaseModel):
    title: str
    priority: Optional[str] = "medium"

class TaskUpdate(BaseModel):
    completed: Optional[bool] = None
    priority: Optional[str] = None
    title: Optional[str] = None

class TaskResponse(BaseModel):
    id: int
    title: str
    priority: str
    completed: bool
    created_at: str

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@app.get("/api/tasks")
def list_tasks(priority: Optional[str] = None, completed: Optional[bool] = None):
    conn = get_db()
    cursor = conn.cursor()
    query = "SELECT * FROM tasks WHERE 1=1"
    params = []
    if priority:
        query += " AND priority = ?"
        params.append(priority.lower())
    if completed is not None:
        query += " AND completed = ?"
        params.append(1 if completed else 0)
    query += " ORDER BY id DESC"
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "priority": r["priority"],
            "completed": bool(r["completed"]),
            "created_at": str(r["created_at"])
        }
        for r in rows
    ]

@app.post("/api/tasks", status_code=201)
def create_task(task: TaskCreate):
    if not task.title.strip():
        raise HTTPException(status_code=400, detail="Title cannot be empty")
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO tasks (title, priority, completed) VALUES (?, ?, 0)",
        (task.title.strip(), task.priority.lower())
    )
    task_id = cursor.lastrowid
    conn.commit()
    cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    row = cursor.fetchone()
    conn.close()
    return {
        "id": row["id"],
        "title": row["title"],
        "priority": row["priority"],
        "completed": bool(row["completed"]),
        "created_at": str(row["created_at"])
    }

@app.patch("/api/tasks/{task_id}")
def update_task(task_id: int, task: TaskUpdate):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    existing = cursor.fetchone()
    if not existing:
        conn.close()
        raise HTTPException(status_code=404, detail="Task not found")

    new_title = task.title if task.title is not None else existing["title"]
    new_priority = task.priority.lower() if task.priority is not None else existing["priority"]
    new_completed = (1 if task.completed else 0) if task.completed is not None else existing["completed"]

    cursor.execute(
        "UPDATE tasks SET title = ?, priority = ?, completed = ? WHERE id = ?",
        (new_title, new_priority, new_completed, task_id)
    )
    conn.commit()
    cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    row = cursor.fetchone()
    conn.close()
    return {
        "id": row["id"],
        "title": row["title"],
        "priority": row["priority"],
        "completed": bool(row["completed"]),
        "created_at": str(row["created_at"])
    }

@app.delete("/api/tasks/{task_id}")
def delete_task(task_id: int):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    if cursor.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="Task not found")
    conn.commit()
    conn.close()
    return {"message": "Task deleted"}

app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def serve_index():
    return FileResponse("static/index.html")

