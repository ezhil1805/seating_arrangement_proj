import sqlite3

def init_db():
    """Initialize SQLite Database"""
    conn = sqlite3.connect('allocation.db')
    cursor = conn.cursor()

    # Create users table for authentication
    cursor.execute('''CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE,
                        password TEXT,
                        role TEXT CHECK(role IN ('admin', 'user'))
                      )''')

    # Create invigilators table
    cursor.execute('''CREATE TABLE IF NOT EXISTS invigilators (
                        id INTEGER PRIMARY KEY,
                        name TEXT,
                        designation TEXT,
                        assigned_days INTEGER DEFAULT 0
                      )''')

    # Create halls table
    cursor.execute('''CREATE TABLE IF NOT EXISTS halls (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        block TEXT,
                        total_halls INTEGER
                      )''')

    # Create timetable table
    cursor.execute('''CREATE TABLE IF NOT EXISTS timetable (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        date TEXT,
                        exams TEXT,
                        session TEXT
                      )''')

    # Create allocation table to store assignments
    cursor.execute('''CREATE TABLE IF NOT EXISTS allocation (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        date TEXT,
                        session TEXT,
                        block TEXT,
                        hall_number INTEGER,
                        invigilator TEXT,
                        designation TEXT
                      )''')

    conn.commit()
    conn.close()

# Run the database setup when this file is executed directly
if __name__ == "__main__":
    init_db()
