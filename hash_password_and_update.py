# hash_password_and_update.py
import bcrypt
from db_connection_b2k import get_connection , initialize_database # or however you get a pymysql connection

def hash_password(plain: str) -> str:
    # returns a unicode string suitable for storing in DB
    return bcrypt.hashpw(plain.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def update_user_password(username: str, plain_password: str):
    hashed = hash_password(plain_password)
    conn = get_connection()
    initialize_database(conn)
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET password_hash=%s WHERE username=%s", (hashed, username))
        conn.commit()
        print(f"Updated {username} with bcrypt hash.")
    finally:
        conn.close()

if __name__ == "__main__":
    update_user_password("user3", "user3")
