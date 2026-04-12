import json
import os
import re
import urllib.error
import urllib.request
from functools import wraps
from flask import render_template, request, redirect, url_for, flash, abort
from flask_login import login_required, current_user
from app.core.db import get_db_connection
from app.features.labs import labs


FALLBACK_LABS = {
    "linux-basics": {
        "id": None,
        "slug": "linux-basics",
        "title": "Linux Basics Lab",
        "description": "Practice core shell commands inside an isolated ephemeral container.",
        "difficulty": "beginner",
        "estimated_minutes": 20,
        "tasks": [
            {"step_order": 1, "instruction": "Run `pwd` to view current directory", "expected_answer": "/workspace", "check_type": "contains", "hint": "Use pwd"},
            {"step_order": 2, "instruction": "Run `ls -la` to inspect files", "expected_answer": ".", "check_type": "contains", "hint": "Try ls -la"},
            {"step_order": 3, "instruction": "Create a file with `echo hello > note.txt`", "expected_answer": "hello", "check_type": "contains", "hint": "Use echo and redirection"},
            {"step_order": 4, "instruction": "Read the file with `cat note.txt`", "expected_answer": "hello", "check_type": "contains", "hint": "Use cat note.txt"},
        ],
    }
}


def admin_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("auth.login", next=request.url))
        if current_user.role != "admin":
            abort(403)
        return func(*args, **kwargs)

    return wrapper


def orchestrator_request(path, method="GET", payload=None):
    base_url = os.environ.get("LAB_ORCHESTRATOR_URL", "http://lab-orchestrator:7000")
    token = os.environ.get("LAB_ORCHESTRATOR_TOKEN", "local-dev-token")
    url = f"{base_url.rstrip('/')}{path}"
    body = None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Lab-Token"] = token
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            data = response.read().decode("utf-8")
            return response.status, json.loads(data) if data else {}
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8")
        try:
            parsed = json.loads(error_body) if error_body else {"error": "Unknown error"}
        except json.JSONDecodeError:
            parsed = {"error": error_body or "Unknown error"}
        return e.code, parsed
    except Exception as e:
        return 503, {"error": f"Orchestrator unavailable: {e}"}


def slugify(text):
    base = re.sub(r"[^a-zA-Z0-9\s-]", "", (text or "").strip().lower())
    base = re.sub(r"[\s_-]+", "-", base).strip("-")
    return base[:100] or "lab"


def load_labs_catalog(active_only=True):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    if active_only:
        cursor.execute(
            """
            SELECT id, slug, title, description, difficulty, estimated_minutes, is_active
            FROM lab_scenarios
            WHERE is_active = TRUE
            ORDER BY created_at ASC
        """
        )
    else:
        cursor.execute(
            """
            SELECT id, slug, title, description, difficulty, estimated_minutes, is_active
            FROM lab_scenarios
            ORDER BY created_at ASC
        """
        )
    scenarios = cursor.fetchall()

    catalog = {}
    for scenario in scenarios:
        cursor.execute(
            """
            SELECT id, step_order, instruction, expected_answer, check_type, hint
            FROM lab_steps
            WHERE scenario_id = %s
            ORDER BY step_order ASC
        """,
            (scenario["id"],),
        )
        steps = cursor.fetchall()
        catalog[scenario["slug"]] = {
            "id": scenario["id"],
            "slug": scenario["slug"],
            "title": scenario["title"],
            "description": scenario.get("description") or "",
            "difficulty": scenario.get("difficulty") or "beginner",
            "estimated_minutes": scenario.get("estimated_minutes") or 20,
            "is_active": bool(scenario.get("is_active")),
            "tasks": steps,
        }

    cursor.close()
    conn.close()

    if not catalog and active_only:
        return FALLBACK_LABS
    return catalog


def get_lab_by_slug(slug):
    catalog = load_labs_catalog(active_only=False)
    return catalog.get(slug)


def evaluate_step(step, exec_result):
    stdout = (exec_result.get("stdout") or "").strip()
    stderr = (exec_result.get("stderr") or "").strip()
    exit_code = int(exec_result.get("exit_code", 1))

    expected = (step.get("expected_answer") or "").strip()
    check_type = (step.get("check_type") or "contains").strip().lower()

    if check_type == "exit_code":
        try:
            return exit_code == int(expected)
        except ValueError:
            return False

    if check_type == "equals":
        return stdout == expected

    if check_type == "stderr_contains":
        return expected.lower() in stderr.lower()

    return expected.lower() in stdout.lower()


def get_active_session(user_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT * FROM lab_sessions
        WHERE user_id = %s AND status = 'active'
        ORDER BY created_at DESC
        LIMIT 1
    """,
        (user_id,),
    )
    session = cursor.fetchone()
    cursor.close()
    conn.close()
    return session


def expire_stale_sessions(user_id):
    ttl_seconds = int(os.environ.get("LAB_SESSION_TTL_SECONDS", "3600"))
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT id FROM lab_sessions
        WHERE user_id = %s
          AND status = 'active'
          AND TIMESTAMPDIFF(SECOND, last_activity, NOW()) > %s
    """,
        (user_id, ttl_seconds),
    )
    stale = cursor.fetchall()
    for row in stale:
        orchestrator_request(
            f"/v1/sessions/{row['id']}?user_id={user_id}",
            method="DELETE",
        )
        cursor.execute(
            """
            UPDATE lab_sessions
            SET status = 'expired', ended_at = CURRENT_TIMESTAMP
            WHERE id = %s
        """,
            (row["id"],),
        )
    conn.commit()
    cursor.close()
    conn.close()


def get_session_history(session_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT command_text, stdout, stderr, exit_code, created_at
        FROM lab_commands
        WHERE session_id = %s
        ORDER BY id ASC
        LIMIT 100
    """,
        (session_id,),
    )
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return rows


def get_lab_progress(user_id, session_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT current_step, completed_steps, total_steps, status
        FROM lab_progress
        WHERE user_id = %s AND session_id = %s
        LIMIT 1
    """,
        (user_id, session_id),
    )
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    return row


@labs.route("/labs")
@login_required
def home():
    expire_stale_sessions(current_user.id)
    active_session = get_active_session(current_user.id)
    history = get_session_history(active_session["id"]) if active_session else []
    labs_catalog = load_labs_catalog(active_only=True)
    active_lab = labs_catalog.get(active_session["lab_key"]) if active_session else None
    progress = get_lab_progress(current_user.id, active_session["id"]) if active_session else None

    current_task = None
    if active_lab and active_lab.get("tasks"):
        tasks = active_lab["tasks"]
        if progress and progress.get("status") == "completed":
            current_task = None
        else:
            current_step = int((progress or {}).get("current_step") or 1)
            current_task = next((s for s in tasks if int(s["step_order"]) == current_step), None)

    return render_template(
        "labs.html",
        labs_catalog=labs_catalog,
        active_session=active_session,
        history=history,
        active_lab=active_lab,
        progress=progress,
        current_task=current_task,
    )


@labs.route("/labs/start", methods=["POST"])
@login_required
def start():
    lab_key = request.form.get("lab_key", "linux-basics")
    labs_catalog = load_labs_catalog(active_only=True)
    if lab_key not in labs_catalog:
        flash("Invalid lab selected.", "danger")
        return redirect(url_for("labs.home"))

    existing = get_active_session(current_user.id)
    if existing:
        flash("An active lab already exists. Stop it first.", "info")
        return redirect(url_for("labs.home"))

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE lab_sessions
        SET status = 'expired', ended_at = CURRENT_TIMESTAMP
        WHERE user_id = %s AND status = 'active'
    """,
        (current_user.id,),
    )
    conn.commit()
    cursor.close()
    conn.close()

    status, data = orchestrator_request(
        "/v1/sessions",
        method="POST",
        payload={"lab_key": lab_key, "user_id": current_user.id},
    )
    if status == 409:
        flash("You already have an active lab session.", "info")
        return redirect(url_for("labs.home"))
    if status != 201:
        flash(data.get("error", "Failed to start lab session."), "danger")
        return redirect(url_for("labs.home"))

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO lab_sessions (id, user_id, lab_key, sandbox_id, status, current_dir)
        VALUES (%s, %s, %s, %s, 'active', %s)
    """,
        (
            data["session_id"],
            current_user.id,
            lab_key,
            data["sandbox_id"],
            data.get("current_dir", "/workspace"),
        ),
    )
    total_steps = len(labs_catalog[lab_key].get("tasks", []))
    cursor.execute(
        """
        INSERT INTO lab_progress (user_id, session_id, scenario_slug, current_step, completed_steps, total_steps, status)
        VALUES (%s, %s, %s, 1, 0, %s, 'in_progress')
        ON DUPLICATE KEY UPDATE
            scenario_slug = VALUES(scenario_slug),
            current_step = 1,
            completed_steps = 0,
            total_steps = VALUES(total_steps),
            status = 'in_progress',
            updated_at = CURRENT_TIMESTAMP
    """,
        (current_user.id, data["session_id"], lab_key, total_steps),
    )
    conn.commit()
    cursor.close()
    conn.close()
    flash("Lab session started.", "success")
    return redirect(url_for("labs.home"))


@labs.route("/labs/exec", methods=["POST"])
@login_required
def run_command():
    command = (request.form.get("command") or "").strip()
    if not command:
        flash("Command cannot be empty.", "danger")
        return redirect(url_for("labs.home"))

    active = get_active_session(current_user.id)
    if not active:
        flash("No active lab session.", "danger")
        return redirect(url_for("labs.home"))

    status, data = orchestrator_request(
        f"/v1/sessions/{active['id']}/exec",
        method="POST",
        payload={
            "command": command,
            "user_id": current_user.id,
            "current_dir": active.get("current_dir") or "/workspace",
        },
    )
    if status != 200:
        flash(data.get("error", "Command execution failed."), "danger")
        return redirect(url_for("labs.home"))

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO lab_commands (session_id, command_text, stdout, stderr, exit_code)
        VALUES (%s, %s, %s, %s, %s)
    """,
        (
            active["id"],
            command,
            data.get("stdout", ""),
            data.get("stderr", ""),
            data.get("exit_code", 1),
        ),
    )
    cursor.execute(
        """
        UPDATE lab_sessions
        SET current_dir = %s, last_activity = CURRENT_TIMESTAMP
        WHERE id = %s
    """,
        (data.get("current_dir", active.get("current_dir")), active["id"]),
    )

    scenario = get_lab_by_slug(active.get("lab_key"))
    if scenario and scenario.get("tasks"):
        cursor.execute(
            """
            SELECT current_step FROM lab_progress
            WHERE user_id = %s AND session_id = %s
            LIMIT 1
        """,
            (current_user.id, active["id"]),
        )
        progress = cursor.fetchone()
        if progress:
            current_step = int(progress[0])
        else:
            current_step = 1
            cursor.execute(
                """
                INSERT INTO lab_progress (user_id, session_id, scenario_slug, current_step, completed_steps, total_steps, status)
                VALUES (%s, %s, %s, 1, 0, %s, 'in_progress')
            """,
                (current_user.id, active["id"], active.get("lab_key"), len(scenario["tasks"])),
            )

        target_step = next((s for s in scenario["tasks"] if int(s["step_order"]) == current_step), None)
        if target_step and evaluate_step(target_step, data):
            next_step = current_step + 1
            total_steps = len(scenario["tasks"])
            if next_step > total_steps:
                cursor.execute(
                    """
                    UPDATE lab_progress
                    SET current_step = %s, completed_steps = %s, status = 'completed', updated_at = CURRENT_TIMESTAMP
                    WHERE user_id = %s AND session_id = %s
                """,
                    (total_steps, total_steps, current_user.id, active["id"]),
                )
                flash("You successfully passed all cases. Scenario completed.", "success")
            else:
                cursor.execute(
                    """
                    UPDATE lab_progress
                    SET current_step = %s, completed_steps = %s, status = 'in_progress', updated_at = CURRENT_TIMESTAMP
                    WHERE user_id = %s AND session_id = %s
                """,
                    (next_step, current_step, current_user.id, active["id"]),
                )
                flash(f"Step {current_step} complete. Continue to step {next_step}.", "success")
        elif target_step:
            hint = (target_step.get("hint") or "").strip()
            if hint:
                flash(f"Not quite right for step {current_step}. Hint: {hint}", "warning")
            else:
                flash(f"Not quite right for step {current_step}. Try again.", "warning")

    conn.commit()
    cursor.close()
    conn.close()
    return redirect(url_for("labs.home"))


@labs.route("/labs/stop", methods=["POST"])
@login_required
def stop():
    active = get_active_session(current_user.id)
    if not active:
        flash("No active lab session.", "info")
        return redirect(url_for("labs.home"))

    status, data = orchestrator_request(
        f"/v1/sessions/{active['id']}?user_id={current_user.id}",
        method="DELETE",
    )

    # 404 means session is already gone in orchestrator; treat as idempotent stop.
    if status not in (200, 204, 404):
        error_msg = data.get("error") if isinstance(data, dict) else str(data)
        flash(error_msg or "Failed to stop lab session cleanly.", "danger")
        return redirect(url_for("labs.home"))

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE lab_sessions
        SET status = 'stopped', ended_at = CURRENT_TIMESTAMP
        WHERE id = %s
    """,
        (active["id"],),
    )
    conn.commit()
    cursor.close()
    conn.close()

    if status == 404:
        flash("Lab session was already stopped in sandbox. Local session is now closed.", "info")
    else:
        flash("Lab session stopped.", "success")

    return redirect(url_for("labs.home"))

    status, data = orchestrator_request(
        f"/v1/sessions/{active['id']}?user_id={current_user.id}",
        method="DELETE",
    )
    if status not in (200, 204):
        flash(data.get("error", "Failed to stop lab session cleanly."), "danger")
        return redirect(url_for("labs.home"))

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        UPDATE lab_sessions
        SET status = 'stopped', ended_at = CURRENT_TIMESTAMP
        WHERE id = %s
    """,
        (active["id"],),
    )
    conn.commit()
    cursor.close()
    conn.close()
    flash("Lab session stopped.", "success")
    return redirect(url_for("labs.home"))


@labs.route("/admin/labs")
@login_required
@admin_required
def admin_labs():
    scenarios = load_labs_catalog(active_only=False)
    return render_template("labs_admin.html", scenarios=scenarios)


@labs.route("/admin/labs/create", methods=["POST"])
@login_required
@admin_required
def admin_create_scenario():
    title = (request.form.get("title") or "").strip()
    slug = slugify(request.form.get("slug") or title)
    description = (request.form.get("description") or "").strip()
    difficulty = (request.form.get("difficulty") or "beginner").strip().lower()
    estimated_minutes = int((request.form.get("estimated_minutes") or "20").strip() or 20)

    if not title:
        flash("Scenario title is required.", "danger")
        return redirect(url_for("labs.admin_labs"))

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO lab_scenarios (slug, title, description, difficulty, estimated_minutes, is_active, created_by)
            VALUES (%s, %s, %s, %s, %s, TRUE, %s)
        """,
            (slug, title, description, difficulty, estimated_minutes, current_user.id),
        )
        conn.commit()
        flash("Scenario created.", "success")
    except Exception as e:
        flash(f"Unable to create scenario: {e}", "danger")
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("labs.admin_labs"))


@labs.route("/admin/labs/<int:scenario_id>/steps/create", methods=["POST"])
@login_required
@admin_required
def admin_create_step(scenario_id):
    step_order = int((request.form.get("step_order") or "1").strip() or 1)
    instruction = (request.form.get("instruction") or "").strip()
    expected_answer = (request.form.get("expected_answer") or "").strip()
    check_type = (request.form.get("check_type") or "contains").strip().lower()
    hint = (request.form.get("hint") or "").strip()

    if not instruction or not expected_answer:
        flash("Step instruction and expected answer are required.", "danger")
        return redirect(url_for("labs.admin_labs"))

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO lab_steps (scenario_id, step_order, instruction, expected_answer, check_type, hint)
            VALUES (%s, %s, %s, %s, %s, %s)
        """,
            (scenario_id, step_order, instruction, expected_answer, check_type, hint),
        )
        conn.commit()
        flash("Step added.", "success")
    except Exception as e:
        flash(f"Unable to add step: {e}", "danger")
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for("labs.admin_labs"))


@labs.route("/admin/labs/<int:scenario_id>/toggle", methods=["POST"])
@login_required
@admin_required
def admin_toggle_scenario(scenario_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE lab_scenarios SET is_active = NOT is_active WHERE id = %s", (scenario_id,))
    conn.commit()
    cursor.close()
    conn.close()
    flash("Scenario status updated.", "success")
    return redirect(url_for("labs.admin_labs"))
