import time
import mysql.connector
from mysql.connector import Error
from app.core.config import Config


def get_db_connection(retries=10, delay=2):
    for attempt in range(retries):
        try:
            conn = mysql.connector.connect(
                host=Config.DB_HOST,
                port=Config.DB_PORT,
                user=Config.DB_USER,
                password=Config.DB_PASSWORD,
                database=Config.DB_NAME,
            )
            return conn
        except Error as e:
            print(f"DB not ready ({attempt + 1}/{retries}): {e}")
            time.sleep(delay)

    raise Exception("Database connection failed after retries")


def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(80) NOT NULL,
            email VARCHAR(120) NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            role VARCHAR(20) DEFAULT 'user',
            api_token VARCHAR(64),
            bio VARCHAR(300),
            profile_picture VARCHAR(255),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS categories (
            id INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(80) NOT NULL,
            color VARCHAR(20) DEFAULT '#3b82f6',
            is_system BOOLEAN DEFAULT FALSE
        )
    """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS notes (
            id INT AUTO_INCREMENT PRIMARY KEY,
            command VARCHAR(255) NOT NULL,
            description TEXT NOT NULL,
            category VARCHAR(50),
            example TEXT,
            tags VARCHAR(500),
            user_id INT,
            is_public BOOLEAN DEFAULT FALSE,
            public_id VARCHAR(36),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS lab_sessions (
            id VARCHAR(36) PRIMARY KEY,
            user_id INT NOT NULL,
            lab_key VARCHAR(64) NOT NULL,
            sandbox_id VARCHAR(128) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'active',
            current_dir VARCHAR(255) DEFAULT '/home/lab/workspace',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_activity TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            ended_at TIMESTAMP NULL,
            INDEX idx_lab_sessions_user_status (user_id, status)
        )
    """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS lab_commands (
            id INT AUTO_INCREMENT PRIMARY KEY,
            session_id VARCHAR(36) NOT NULL,
            command_text TEXT NOT NULL,
            stdout MEDIUMTEXT,
            stderr MEDIUMTEXT,
            exit_code INT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_lab_commands_session (session_id),
            CONSTRAINT fk_lab_commands_session FOREIGN KEY (session_id)
                REFERENCES lab_sessions(id) ON DELETE CASCADE
        )
    """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS lab_scenarios (
            id INT AUTO_INCREMENT PRIMARY KEY,
            slug VARCHAR(100) NOT NULL UNIQUE,
            title VARCHAR(150) NOT NULL,
            description TEXT,
            difficulty VARCHAR(20) DEFAULT 'beginner',
            estimated_minutes INT DEFAULT 20,
            is_active BOOLEAN DEFAULT TRUE,
            created_by INT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS lab_steps (
            id INT AUTO_INCREMENT PRIMARY KEY,
            scenario_id INT NOT NULL,
            step_order INT NOT NULL,
            instruction TEXT NOT NULL,
            expected_answer TEXT NOT NULL,
            check_type VARCHAR(30) DEFAULT 'contains',
            hint TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY ux_lab_steps_order (scenario_id, step_order),
            CONSTRAINT fk_lab_steps_scenario FOREIGN KEY (scenario_id)
                REFERENCES lab_scenarios(id) ON DELETE CASCADE
        )
    """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS lab_progress (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            session_id VARCHAR(36) NOT NULL,
            scenario_slug VARCHAR(100) NOT NULL,
            current_step INT DEFAULT 1,
            completed_steps INT DEFAULT 0,
            total_steps INT DEFAULT 0,
            status VARCHAR(20) DEFAULT 'in_progress',
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY ux_lab_progress_user_session (user_id, session_id)
        )
    """
    )

    cursor.execute(
        """
        SELECT COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'notes'
    """
    )
    existing_notes_cols = {row[0] for row in cursor.fetchall()}
    if "user_id" not in existing_notes_cols:
        cursor.execute("ALTER TABLE notes ADD COLUMN IF NOT EXISTS user_id INT")
    if "is_public" not in existing_notes_cols:
        cursor.execute(
            "ALTER TABLE notes ADD COLUMN IF NOT EXISTS is_public BOOLEAN DEFAULT FALSE"
        )
    if "public_id" not in existing_notes_cols:
        cursor.execute("ALTER TABLE notes ADD COLUMN IF NOT EXISTS public_id VARCHAR(36)")
    if "created_at" not in existing_notes_cols:
        cursor.execute(
            "ALTER TABLE notes ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
        )

    cursor.execute(
        """
        SELECT COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users'
    """
    )
    existing_user_cols = {row[0] for row in cursor.fetchall()}
    if "role" not in existing_user_cols:
        cursor.execute(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(20) DEFAULT 'user'"
        )
    if "api_token" not in existing_user_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS api_token VARCHAR(64)")
    if "bio" not in existing_user_cols:
        cursor.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS bio VARCHAR(300)")
    if "profile_picture" not in existing_user_cols:
        cursor.execute(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS profile_picture VARCHAR(255)"
        )
    if "created_at" not in existing_user_cols:
        cursor.execute(
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
        )

    try:
        cursor.execute(
            """
            SELECT COUNT(*) FROM INFORMATION_SCHEMA.STATISTICS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'email' AND NON_UNIQUE = 0
        """
        )
        if cursor.fetchone()[0] == 0:
            cursor.execute("CREATE UNIQUE INDEX ux_users_email ON users (email)")
    except mysql.connector.Error as err:
        if err.errno != 1061:
            raise

    try:
        cursor.execute(
            """
            SELECT COUNT(*) FROM INFORMATION_SCHEMA.STATISTICS
            WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'username' AND NON_UNIQUE = 0
        """
        )
        if cursor.fetchone()[0] == 0:
            cursor.execute("CREATE UNIQUE INDEX ux_users_username ON users (username)")
    except mysql.connector.Error as err:
        if err.errno != 1061:
            raise

    cursor.execute(
        """
        SELECT COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'categories'
    """
    )
    existing_category_cols = {row[0] for row in cursor.fetchall()}
    if "color" not in existing_category_cols:
        cursor.execute(
            "ALTER TABLE categories ADD COLUMN IF NOT EXISTS color VARCHAR(20) DEFAULT '#3b82f6'"
        )
    if "is_system" not in existing_category_cols:
        cursor.execute(
            "ALTER TABLE categories ADD COLUMN IF NOT EXISTS is_system BOOLEAN DEFAULT FALSE"
        )

    cursor.execute("SELECT name FROM categories")
    existing_category_names = {row[0].strip().lower() for row in cursor.fetchall() if row[0]}

    default_categories = [
        ("Docker", "#3b82f6"),
        ("Kubernetes", "#6366f1"),
        ("Linux", "#22c55e"),
        ("CI/CD", "#f59e0b"),
        ("AWS", "#f97316"),
        ("Monitoring", "#a855f7"),
        ("Other", "#64748b"),
    ]

    for name, color in default_categories:
        if name.lower() not in existing_category_names:
            try:
                cursor.execute(
                    "INSERT INTO categories (name, color, is_system) VALUES (%s, %s, TRUE)",
                    (name, color),
                )
            except mysql.connector.Error as err:
                if err.errno != 1062:
                    raise
    # Concurrency-safe seed: multiple workers may execute init_db at startup.
    default_lab_scenarios = [
        {
            "slug": "linux-basics",
            "title": "Linux Basics Lab",
            "description": "Practice essential shell commands inside an isolated environment.",
            "difficulty": "beginner",
            "estimated_minutes": 20,
            "steps": [
                (1, "Run `pwd` to show your current working directory.", "/workspace", "contains", "You can use the `pwd` command."),
                (2, "Run `ls -la` to list all files, including hidden ones.", ".", "contains", "The `-la` flags show all files in long format."),
                (3, "Create a file named `note.txt` with content `hello`.", "0", "exit_code", "Try: echo hello > note.txt"),
                (4, "Display the contents of `note.txt`.", "hello", "contains", "Use `cat note.txt`."),
            ],
        },
        {
            "slug": "linux-files-and-folders",
            "title": "Linux Files and Folders",
            "description": "Create directories, move files, and verify structure.",
            "difficulty": "beginner",
            "estimated_minutes": 20,
            "steps": [
                (1, "Create directories `project/src` and `project/docs`.", "0", "exit_code", "Use `mkdir -p project/src project/docs`."),
                (2, "Create file `project/src/main.txt` with text `devops`.", "0", "exit_code", "Use `echo devops > project/src/main.txt`."),
                (3, "Move `main.txt` to `project/docs/README.txt`.", "0", "exit_code", "Use `mv`."),
                (4, "List files under `project/docs` and verify `README.txt` exists.", "README.txt", "contains", "Use `ls -la project/docs`."),
            ],
        },
        {
            "slug": "linux-text-tools",
            "title": "Linux Text Tools",
            "description": "Practice grep, sort, and wc with a small dataset.",
            "difficulty": "beginner",
            "estimated_minutes": 20,
            "steps": [
                (1, "Create `words.txt` containing: alpha, beta, gamma (one per line).", "0", "exit_code", "Use `printf` with newline characters and redirect to file."),
                (2, "Find the line containing `beta`.", "beta", "contains", "Use `grep beta words.txt`."),
                (3, "Count the number of lines in `words.txt`.", "3", "contains", "Use `wc -l words.txt`."),
                (4, "Sort `words.txt` in reverse and print only first line.", "gamma", "contains", "Use `sort -r words.txt | head -n 1`."),
            ],
        },
        {
            "slug": "linux-permissions",
            "title": "Linux Permissions Basics",
            "description": "Create a script, make it executable, and run it.",
            "difficulty": "beginner",
            "estimated_minutes": 20,
            "steps": [
                (1, "Create `script.sh` with content: echo ready.", "0", "exit_code", "Use `echo 'echo ready' > script.sh`."),
                (2, "Make `script.sh` executable.", "0", "exit_code", "Use `chmod +x script.sh`."),
                (3, "Check permissions of `script.sh` and confirm execute bit exists.", "x", "contains", "Use `stat -c '%A' script.sh` or `ls -l script.sh`."),
                (4, "Run `./script.sh` and verify output.", "ready", "contains", "Execute the script directly."),
            ],
        },
    ]

    for scenario in default_lab_scenarios:
        cursor.execute(
            """
            INSERT INTO lab_scenarios (slug, title, description, difficulty, estimated_minutes, is_active)
            VALUES (%s, %s, %s, %s, %s, TRUE)
            ON DUPLICATE KEY UPDATE
                title = VALUES(title),
                description = VALUES(description),
                difficulty = VALUES(difficulty),
                estimated_minutes = VALUES(estimated_minutes)
        """,
            (
                scenario["slug"],
                scenario["title"],
                scenario["description"],
                scenario["difficulty"],
                scenario["estimated_minutes"],
            ),
        )
        cursor.execute("SELECT id FROM lab_scenarios WHERE slug = %s", (scenario["slug"],))
        scenario_row = cursor.fetchone()
        if not scenario_row:
            continue

        scenario_id = scenario_row[0]
        for step in scenario["steps"]:
            cursor.execute(
                """
                INSERT INTO lab_steps (scenario_id, step_order, instruction, expected_answer, check_type, hint)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    instruction = VALUES(instruction),
                    expected_answer = VALUES(expected_answer),
                    check_type = VALUES(check_type),
                    hint = VALUES(hint)
            """,
                (scenario_id, step[0], step[1], step[2], step[3], step[4]),
            )

    conn.commit()
    cursor.close()
    conn.close()

    print("Database initialized successfully")
