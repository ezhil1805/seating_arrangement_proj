from flask import Flask, render_template, request, redirect, url_for, session, send_file
import sqlite3
import os
import pandas as pd
from collections import defaultdict
import numpy as np
from itertools import cycle
from fpdf import FPDF
from db_setup import init_db

app = Flask(__name__)
app.secret_key = 'your_secret_key'
UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# Initialize database
init_db()

def get_db_connection():
    conn = sqlite3.connect('allocation.db')
    conn.row_factory = sqlite3.Row
    return conn

@app.route('/')
def home():
    if 'user' in session:
        return render_template('home.html', username=session['user'])
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        role = request.form['role']

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("INSERT INTO users (username, password, role) VALUES (?, ?, ?)", (username, password, role))
        conn.commit()
        conn.close()

        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users WHERE username = ? AND password = ?", (username, password))
        user = cursor.fetchone()
        conn.close()
        
        if user:
            session['user'] = user['username']
            session['role'] = user['role']
            return redirect(url_for('home'))
        
        return "Invalid Credentials"
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('user', None)
    session.pop('role', None)
    return redirect(url_for('login'))

@app.route('/invigilator_allocation')
def invigilator_allocation():
    if 'user' in session:
        return render_template('upload.html')
    return redirect(url_for('login'))

@app.route('/upload', methods=['POST'])
def upload_files():
    if 'user' not in session:
        return redirect(url_for('login'))

    invigilator_file = request.files['invigilators']
    hall_file = request.files['halls']
    timetable_file = request.files['timetable']

    if invigilator_file and hall_file and timetable_file:
        invigilator_path = os.path.join(UPLOAD_FOLDER, 'invigilators.csv')
        hall_path = os.path.join(UPLOAD_FOLDER, 'halls.csv')
        timetable_path = os.path.join(UPLOAD_FOLDER, 'timetable.csv')

        invigilator_file.save(invigilator_path)
        hall_file.save(hall_path)
        timetable_file.save(timetable_path)

        process_data(invigilator_path, hall_path, timetable_path)

        return "Files uploaded and processed successfully! <a href='/download'>Download Allocation</a>"

    return "File upload failed!"

def process_data(invigilator_path, hall_path, timetable_path):
    invigilators = pd.read_csv(invigilator_path, names=['id', 'name', 'designation'])
    halls = pd.read_csv(hall_path, names=['block', 'total_halls'])
    timetable = pd.read_csv(timetable_path, names=['date', 'exams', 'session'])
    timetable = timetable.sort_values(by='date')

    # Count faculty ranks
    num_assistant = (invigilators['designation'] == 'Assistant Professor').sum()
    num_associate = (invigilators['designation'] == 'Associate Professor').sum()
    num_professor = (invigilators['designation'] == 'Professor').sum()

    total_duties = sum(halls['total_halls']) * len(timetable)

    # Weight calculation
    w_professor = 1
    w_associate = (num_professor / num_associate) if num_associate else 2
    w_assistant = (num_professor / num_assistant) if num_assistant else 3
    scale = max(w_assistant, w_associate, w_professor)
    weight_assistant = round((w_assistant / scale) * 5)
    weight_associate = round((w_associate / scale) * 5)
    weight_professor = 1
    if weight_assistant <= weight_associate:
        weight_assistant = weight_associate + 1
    if weight_associate <= weight_professor:
        weight_associate = weight_professor + 1
    total_weight = (weight_assistant * num_assistant +
                    weight_associate * num_associate +
                    weight_professor * num_professor)
    duty_per_weight = total_duties / total_weight if total_weight > 0 else 0
    duties_distribution = {
        'Assistant Professor': round(weight_assistant * duty_per_weight),
        'Associate Professor': round(weight_associate * duty_per_weight),
        'Professor': round(weight_professor * duty_per_weight),
    }

    invigilators['allowed_duties'] = invigilators['designation'].map(duties_distribution)
    invigilators['assigned_count'] = 0

    allocation = []
    session_tracker = defaultdict(set)
    invigilator_history = defaultdict(list)

    for _, exam in timetable.iterrows():
        date = exam['date']
        session = exam['session']
        assigned_today = set()

        for _, hall in halls.iterrows():
            block = hall['block']
            total_halls = hall['total_halls']

            for hall_num in range(1, total_halls + 1):
                eligible = invigilators[
                    (invigilators['assigned_count'] < invigilators['allowed_duties']) &
                    (~invigilators['name'].isin(assigned_today))
                ]

                def was_recently_in_block(name):
                    history = invigilator_history[name]
                    return any(b == block for (_, b, _) in history[-3:])  # last 3 allocations

                eligible = eligible[~eligible['name'].apply(was_recently_in_block)]

                if eligible.empty:
                    eligible = invigilators[
                        (invigilators['assigned_count'] < invigilators['allowed_duties']) &
                        (~invigilators['name'].isin(assigned_today))
                    ]

                if eligible.empty:
                    invigilators['assigned_count'] = 0
                    eligible = invigilators

                selected = eligible.sort_values(
                    by=['allowed_duties', 'assigned_count'],
                    ascending=[False, True]
                ).iloc[0]

                invigilators.loc[selected.name, 'assigned_count'] += 1
                assigned_today.add(selected['name'])
                invigilator_history[selected['name']].append((date, block, hall_num))

                allocation.append([
                    date, session, block, hall_num,
                    selected['name'], selected['designation']
                ])

    allocation_df = pd.DataFrame(
        allocation,
        columns=['Date', 'Session', 'Block', 'Hall Number', 'Invigilator', 'Designation']
    )
    allocation_df.to_csv(os.path.join(UPLOAD_FOLDER, 'allocation.csv'), index=False)


@app.route('/download')
def download_file():
    if 'user' not in session:
        return redirect(url_for('login'))
    return send_file(os.path.join(UPLOAD_FOLDER, 'allocation.csv'), as_attachment=True)

@app.route('/seating_allocation', methods=['GET', 'POST'])
def seating_allocation():
    if 'role' not in session or session['role'] != 'admin':
        return redirect(url_for('login'))

    if request.method == 'POST':
        # Get uploaded files
        files = {key: request.files[key] for key in [
            "cse_students", "csbs_students", "ece_students", "aids_students",
            "cse_timetable", "csbs_timetable", "ece_timetable", "aids_timetable",
            "eee_block_halls"
        ]}

        # Save uploaded files
        file_paths = {key: os.path.join(UPLOAD_FOLDER, f"{key}.csv") for key in files}
        for key, file in files.items():
            file.save(file_paths[key])

        # Process seating allocation
        process_seating_allocation(file_paths)

        return "Seating Allocation Processed Successfully! <a href='/download_seating_report'>Download Seating Report (PDF)</a>"

    return render_template('seating_allocation.html')

def process_seating_allocation(file_paths):
    # Load student data
    department_data = {
        "CSE": pd.read_csv(file_paths["cse_students"]),
        "CSBS": pd.read_csv(file_paths["csbs_students"]),
        "ECE": pd.read_csv(file_paths["ece_students"]),
        "AIDS": pd.read_csv(file_paths["aids_students"])
    }

    # Load timetable data
    timetable_data = {
        "CSE": pd.read_csv(file_paths["cse_timetable"]),
        "CSBS": pd.read_csv(file_paths["csbs_timetable"]),
        "ECE": pd.read_csv(file_paths["ece_timetable"]),
        "AIDS": pd.read_csv(file_paths["aids_timetable"])
    }

    # Load block and hall details
    eee_block_halls = pd.read_csv(file_paths["eee_block_halls"])

    allocated_seating = []

    num_blocks = 3
    num_halls_per_block = 5
    students_per_hall = 26  # Each hall holds exactly 26 students (13 per dept)

    used_students = set()  # Track students already assigned

    # Extract Exam Date
    exam_dates = pd.concat([df[['Date']] for df in timetable_data.values()]).dropna().drop_duplicates()
    exam_date = exam_dates.iloc[0]['Date'] if not exam_dates.empty else "Unknown Date"

    department_order = list(department_data.keys())
    dept_index = 0  # Track department pairs dynamically

    for block_count in range(1, num_blocks + 1):  # Iterate through 3 blocks
        hall_number = 1  # Reset hall numbers per block

        if dept_index >= len(department_order) - 1:
            break  # Stop if no department pairs remain

        dept1 = department_order[dept_index]  # Pick first department
        dept2 = department_order[dept_index + 1]  # Pick second department

        allocated_students = 0

        while hall_number <= num_halls_per_block and allocated_students < 140:
            # Select first 13 students from the student list
            start_index = (hall_number - 1) * 13  # Ensure numbers increment correctly
            students_dept1 = department_data[dept1].iloc[start_index:start_index + 13]
            students_dept2 = department_data[dept2].iloc[start_index:start_index + 13]


            # Get unique exam subjects for each department
            exam_subjects_dept1 = timetable_data[dept1]["Subject"].dropna().unique()
            exam_subjects_dept2 = timetable_data[dept2]["Subject"].dropna().unique()

            # Assign the first available subject to students
            students_dept1["Subject"] = exam_subjects_dept1[0] if len(exam_subjects_dept1) > 0 else "Unknown"
            students_dept2["Subject"] = exam_subjects_dept2[0] if len(exam_subjects_dept2) > 0 else "Unknown"

            if students_dept1.empty or students_dept2.empty:  # If one dept runs out, continue
                break

            start_num1, end_num1 = students_dept1['Register Number'].min(), students_dept1['Register Number'].max()
            start_num2, end_num2 = students_dept2['Register Number'].min(), students_dept2['Register Number'].max()

            allocated_seating.append([f"EEE Block {block_count}", hall_number, dept1, f"{start_num1} - {end_num1}"])
            allocated_seating.append([f"EEE Block {block_count}", hall_number, dept2, f"{start_num2} - {end_num2}"])

            used_students.update(students_dept1['Register Number'])
            used_students.update(students_dept2['Register Number'])

            allocated_students += 26
            hall_number += 1

        # If remaining students exist, they go into Hall 1 of the next block
        dept_index += 2  # Move to next department pair in the next block

    # Generate PDF output
    create_pdf(allocated_seating, exam_date)

def create_pdf(allocated_seating, exam_date):
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Arial", "B", 12)

    # **Include Exam Date at the Top**
    pdf.cell(200, 10, f"Seating Allocation Report - {exam_date}", ln=True, align="C")

    block_hall_data = pd.DataFrame(allocated_seating, columns=["Block", "Hall", "Department", "Register Numbers"])

    for block in block_hall_data["Block"].unique():
        pdf.set_font("Arial", "B", 10)
        pdf.cell(200, 8, block, ln=True, align="L")  # Displays "EEE Block X"

        block_data = block_hall_data[block_hall_data["Block"] == block]
        pdf.set_font("Arial", "", 10)

        for hall in block_data["Hall"].unique():
            hall_data = block_data[block_data["Hall"] == hall]
            pdf.cell(50, 8, f"Hall {hall}", border=1)
            for _, row in hall_data.iterrows():
                pdf.cell(50, 8, row["Department"], border=1)
                pdf.cell(80, 8, row["Register Numbers"], border=1)
                pdf.ln()

    pdf_path = os.path.join(UPLOAD_FOLDER, "seating_allocation.pdf")
    pdf.output(pdf_path)

@app.route('/download_seating_report')
def download_seating_report():
    if 'user' not in session:
        return redirect(url_for('login'))
    return send_file(os.path.join(UPLOAD_FOLDER, 'seating_allocation.pdf'), as_attachment=True)

@app.route('/my_duties')
def my_duties():
    if 'user' not in session:
        return redirect(url_for('login'))

    username = session['user']

    # Load allocation.csv
    allocation_path = os.path.join(UPLOAD_FOLDER, 'allocation.csv')
    if not os.path.exists(allocation_path):
        return "No duty allocation found."

    df = pd.read_csv(allocation_path)
    user_duties = df[df['Invigilator'].str.lower() == username.lower()]

    return render_template('my_duties.html', duties=user_duties.to_dict(orient='records'), username=username)


if __name__ == '__main__':
    app.run(debug=True)
