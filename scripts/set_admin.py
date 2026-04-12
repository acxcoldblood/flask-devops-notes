import argparse
import os
import sys

import mysql.connector
from mysql.connector import Error
from dotenv import load_dotenv

load_dotenv(dotenv_path=".env")


def promote_user_to_admin(email: str) -> int:
    conn = None
    cursor = None
    try:
        conn = mysql.connector.connect(
            host=os.getenv("DB_HOST"),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            database=os.getenv("DB_NAME"),
            port=int(os.getenv("DB_PORT", "3306")),
        )
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET role = 'admin' WHERE email = %s", (email,))
        conn.commit()
        return cursor.rowcount
    except Error as err:
        print(f"Database error: {err}")
        return -1
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Promote an existing user to admin role.")
    parser.add_argument("--email", required=True, help="Email of the existing user account")
    args = parser.parse_args()

    updated = promote_user_to_admin(args.email.strip())
    if updated < 0:
        return 1
    if updated == 0:
        print("No matching user found. Register first, then run this command again.")
        return 1

    print(f"User '{args.email}' is now an admin.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
