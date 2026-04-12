import json
import os
import shlex
import subprocess
import time
import uuid
from functools import wraps
from flask import Flask, jsonify, request

app = Flask(__name__)

MAX_COMMAND_LEN = 300
SESSION_TTL_SECONDS = int(os.environ.get("LAB_SESSION_TTL_SECONDS", "3600"))
LAB_TOKEN = os.environ.get("LAB_ORCHESTRATOR_TOKEN", "local-dev-token")
LAB_RUNNER_IMAGE = os.environ.get("LAB_RUNNER_IMAGE", "ubuntu:22.04")
EXEC_TIMEOUT_SECONDS = int(os.environ.get("LAB_EXEC_TIMEOUT_SECONDS", "4"))
MAX_STDOUT_BYTES = int(os.environ.get("LAB_MAX_STDOUT_BYTES", "8000"))
MAX_STDERR_BYTES = int(os.environ.get("LAB_MAX_STDERR_BYTES", "4000"))

LAB_POLICIES = {
    "linux-basics": {
        "allowed_binaries": {
            "pwd",
            "ls",
            "cd",
            "cat",
            "echo",
            "mkdir",
            "touch",
            "rm",
            "cp",
            "mv",
            "grep",
            "find",
            "head",
            "tail",
            "wc",
            "date",
            "uname",
            "clear",
        }
    }
}

FORBIDDEN_PATTERNS = {
    "&&",
    "||",
    ";",
    "`",
    "$(",
    "${",
    "\x00",
    "\n",
    "\r",
}


def require_token(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = request.headers.get("X-Lab-Token", "")
        if token != LAB_TOKEN:
            return jsonify({"error": "Unauthorized"}), 401
        return fn(*args, **kwargs)

    return wrapper


def docker_cmd(args, timeout=8):
    return subprocess.run(
        ["docker"] + args,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def list_managed_containers():
    result = docker_cmd(
        [
            "ps",
            "-q",
            "--filter",
            "label=dnotes.lab.managed=true",
        ],
        timeout=8,
    )
    if result.returncode != 0:
        return []
    return [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]


def inspect_container(container_id):
    result = docker_cmd(["inspect", container_id], timeout=8)
    if result.returncode != 0:
        return None
    try:
        data = result.stdout or ""
        parsed = json.loads(data)
        if not parsed:
            return None
        return parsed[0]
    except Exception:
        return None


def find_session_container(session_id):
    result = docker_cmd(
        [
            "ps",
            "-q",
            "--filter",
            "label=dnotes.lab.managed=true",
            "--filter",
            f"label=dnotes.lab.session_id={session_id}",
        ],
        timeout=8,
    )
    if result.returncode != 0:
        container_id = None
    else:
        container_id = (result.stdout or "").strip() or None

    # Backward compatibility for legacy sessions created before labels existed.
    if not container_id:
        legacy_name = f"dnotes-lab-{session_id[:8]}"
        legacy = docker_cmd(
            [
                "ps",
                "-q",
                "--filter",
                f"name=^{legacy_name}$",
            ],
            timeout=8,
        )
        if legacy.returncode == 0:
            container_id = (legacy.stdout or "").strip() or None

    return container_id


def find_user_active_container(user_id):
    result = docker_cmd(
        [
            "ps",
            "-q",
            "--filter",
            "label=dnotes.lab.managed=true",
            "--filter",
            f"label=dnotes.lab.user_id={user_id}",
        ],
        timeout=8,
    )
    if result.returncode != 0:
        return None
    return (result.stdout or "").strip() or None


def cleanup_expired_sessions():
    now = time.time()
    for container_id in list_managed_containers():
        info = inspect_container(container_id)
        if not info:
            continue
        labels = info.get("Config", {}).get("Labels", {}) or {}
        created = labels.get("dnotes.lab.created_at")
        if not created:
            continue
        try:
            created_ts = float(created)
        except ValueError:
            continue
        if now - created_ts > SESSION_TTL_SECONDS:
            docker_cmd(["rm", "-f", container_id], timeout=6)


def validate_command(command, lab_key):
    if not command or len(command) > MAX_COMMAND_LEN:
        return "Command is empty or too long."

    for pattern in FORBIDDEN_PATTERNS:
        if pattern in command:
            return f"Command contains forbidden token: {pattern}"

    try:
        parts = shlex.split(command)
    except ValueError:
        return "Unable to parse command."

    if not parts:
        return "Command is empty."

    binary = parts[0]
    policy = LAB_POLICIES.get(lab_key, {})
    allowed_binaries = policy.get("allowed_binaries", set())
    if binary not in allowed_binaries:
        return f"Command `{binary}` is not allowed in this lab."

    return None


@app.get("/health")
def health():
    cleanup_expired_sessions()
    return jsonify({"status": "ok", "active_sessions": len(list_managed_containers())})


@app.post("/v1/sessions")
@require_token
def create_session():
    cleanup_expired_sessions()
    payload = request.get_json(silent=True) or {}
    lab_key = payload.get("lab_key", "linux-basics")
    user_id = payload.get("user_id")

    if not user_id:
        return jsonify({"error": "user_id is required"}), 400
    if lab_key != "linux-basics":
        return jsonify({"error": "Only linux-basics is currently supported"}), 400

    existing = find_user_active_container(user_id)
    if existing:
        info = inspect_container(existing) or {}
        labels = info.get("Config", {}).get("Labels", {}) or {}
        return (
            jsonify(
                {
                    "error": "Active session already exists for this user.",
                    "existing_session_id": labels.get("dnotes.lab.session_id"),
                }
            ),
            409,
        )

    session_id = str(uuid.uuid4())
    container_name = f"dnotes-lab-{session_id[:8]}"
    start_cmd = [
        "run",
        "-d",
        "--name",
        container_name,
        "--read-only",
        "--network",
        "none",
        "--pids-limit",
        "128",
        "--memory",
        "256m",
        "--cpus",
        "0.50",
        "--security-opt",
        "no-new-privileges",
        "--cap-drop",
        "ALL",
        "--user",
        "1000:1000",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,size=64m,uid=1000,gid=1000",
        "--tmpfs",
        "/workspace:rw,nosuid,nodev,size=128m,uid=1000,gid=1000",
        "--label",
        "dnotes.lab.managed=true",
        "--label",
        f"dnotes.lab.session_id={session_id}",
        "--label",
        f"dnotes.lab.user_id={user_id}",
        "--label",
        f"dnotes.lab.lab_key={lab_key}",
        "--label",
        f"dnotes.lab.created_at={time.time()}",
        LAB_RUNNER_IMAGE,
        "sh",
        "-lc",
        "cd /workspace && sleep 36000",
    ]
    result = docker_cmd(start_cmd, timeout=15)
    if result.returncode != 0:
        return jsonify({"error": result.stderr.strip() or "Failed to create sandbox"}), 500

    sandbox_id = result.stdout.strip()
    return (
        jsonify(
            {
                "session_id": session_id,
                "sandbox_id": sandbox_id,
                "current_dir": "/workspace",
            }
        ),
        201,
    )


@app.post("/v1/sessions/<session_id>/exec")
@require_token
def exec_command(session_id):
    cleanup_expired_sessions()
    container_id = find_session_container(session_id)
    if not container_id:
        return jsonify({"error": "Session not found"}), 404

    payload = request.get_json(silent=True) or {}
    command = (payload.get("command") or "").strip()
    user_id = payload.get("user_id")
    current_dir = (payload.get("current_dir") or "/workspace").strip()
    if not current_dir.startswith("/"):
        current_dir = "/workspace"

    container_info = inspect_container(container_id)
    labels = container_info.get("Config", {}).get("Labels", {}) if container_info else {}
    lab_key = labels.get("dnotes.lab.lab_key", "linux-basics")
    expected_user = labels.get("dnotes.lab.user_id")
    if expected_user and str(user_id) != str(expected_user):
        return jsonify({"error": "Forbidden session access"}), 403

    validation_error = validate_command(command, lab_key)
    if validation_error:
        return jsonify({"error": validation_error}), 400

    safe_cwd = shlex.quote(current_dir)
    wrapped = (
        f"cd {safe_cwd} && {command}; "
        "ec=$?; "
        "printf '\\n__LAB_PWD__%s' \"$(pwd)\"; "
        "exit $ec"
    )

    result = docker_cmd(
        ["exec", container_id, "sh", "-lc", wrapped],
        timeout=EXEC_TIMEOUT_SECONDS,
    )

    stdout = (result.stdout or "")[-MAX_STDOUT_BYTES:]
    stderr = (result.stderr or "")[-MAX_STDERR_BYTES:]
    marker = "__LAB_PWD__"
    resolved_dir = current_dir
    if marker in stdout:
        output, marker_value = stdout.rsplit(marker, 1)
        stdout = output.rstrip("\n")
        marker_value = marker_value.strip()
        if marker_value.startswith("/"):
            resolved_dir = marker_value

    return (
        jsonify(
            {
                "stdout": stdout,
                "stderr": stderr,
                "exit_code": result.returncode,
                "current_dir": resolved_dir,
            }
        ),
        200,
    )


@app.delete("/v1/sessions/<session_id>")
@require_token
def stop_session(session_id):
    cleanup_expired_sessions()
    container_id = find_session_container(session_id)
    if not container_id:
        return jsonify({"error": "Session not found"}), 404

    user_id = request.args.get("user_id")
    container_info = inspect_container(container_id)
    labels = container_info.get("Config", {}).get("Labels", {}) if container_info else {}
    expected_user = labels.get("dnotes.lab.user_id")
    if expected_user and str(user_id) != str(expected_user):
        return jsonify({"error": "Forbidden session access"}), 403

    docker_cmd(["rm", "-f", container_id], timeout=8)
    return jsonify({"status": "stopped"}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=7000)
