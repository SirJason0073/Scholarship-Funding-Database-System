"""
PROFESSIONAL SCHOLARSHIP MANAGEMENT SYSTEM v2.0 - FIXED
Clean Role-Based Architecture
Roles: Student, Donor, Admin
"""

import PySimpleGUI as sg
import psycopg2
from psycopg2.extras import RealDictCursor
import hashlib
from datetime import datetime
import traceback

# ============================================================
# DATABASE CONFIGURATION
# ============================================================
DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 5432,
    "dbname": "scholarship_system",
    "user": "khantzayar",
    "password": "12345678"
}

# ============================================================
# GLOBAL STATE
# ============================================================
CURRENT_USER = None
CURRENT_ROLE = None  # 'student', 'donor', or 'admin'

# ============================================================
# DATABASE HELPER FUNCTIONS
# ============================================================
def get_conn():
    return psycopg2.connect(**DB_CONFIG)

def execute(query, params=None):
    conn = get_conn()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(query, params or ())
    finally:
        conn.close()

def fetch_all(query, params=None):
    conn = get_conn()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query, params or ())
                return cur.fetchall()
    finally:
        conn.close()

def fetch_one(query, params=None):
    conn = get_conn()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query, params or ())
                return cur.fetchone()
    finally:
        conn.close()

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

"""
PATCH 2: CORE FUNCTIONS
Add these functions to your existing code (after the database helper functions section)
Place these BEFORE the window creation functions
"""

# ============================================================
# ELIGIBILITY CHECKING FUNCTIONS
# ============================================================

def check_student_eligibility(student_id, scholarship_id):
    """
    Check if student meets scholarship eligibility criteria
    Returns: (eligible: bool, reasons: list, criteria: dict)
    """
    try:
        # Get student profile
        student = fetch_one("SELECT * FROM students WHERE id = %s", (student_id,))
        if not student:
            return False, ["Student profile not found"], None
        
        # Get scholarship criteria
        criteria = fetch_one("""
            SELECT * FROM eligibility_criteria 
            WHERE scholarship_id = %s
        """, (scholarship_id,))
        
        if not criteria:
            return True, [], None  # No criteria = everyone eligible
        
        reasons = []
        eligible = True
        
        # Check GPA requirement
        if criteria['min_gpa']:
            if not student['gpa'] or float(student['gpa']) < float(criteria['min_gpa']):
                eligible = False
                student_gpa = float(student['gpa']) if student['gpa'] else 0.0
                reasons.append(f"GPA requirement not met (need {criteria['min_gpa']}, you have {student_gpa})")
        
        # Check major/program requirement
        if criteria['required_major'] and criteria['required_major'] != 'Any Major':
            student_program = student['program'] if student['program'] else ''
            if student_program.lower() != criteria['required_major'].lower():
                eligible = False
                reasons.append(f"Major requirement not met (need {criteria['required_major']}, you have {student_program or 'N/A'})")
        
        # Note: Need-based check would require additional field in students table
        # For now, we'll just note it in the criteria but not auto-reject
        
        return eligible, reasons, criteria
        
    except Exception as e:
        print(f"Error checking eligibility: {e}")
        traceback.print_exc()
        return False, [f"Error: {e}"], None


def get_scholarship_with_criteria(scholarship_id):
    """
    Get scholarship details including eligibility criteria
    """
    try:
        scholarship = fetch_one("""
            SELECT s.*, d.name as donor_name,
                   ec.min_gpa, ec.required_major, ec.need_based, ec.criterion_text
            FROM scholarships s
            LEFT JOIN donors d ON s.donor_id = d.id
            LEFT JOIN eligibility_criteria ec ON s.id = ec.scholarship_id
            WHERE s.id = %s
        """, (scholarship_id,))
        return scholarship
    except Exception as e:
        print(f"Error getting scholarship with criteria: {e}")
        traceback.print_exc()
        return None


def get_all_scholarships_with_eligibility(student_id=None):
    """
    Get all active scholarships with eligibility indicators for a student
    Returns list of scholarships with 'eligible' flag added
    """
    try:
        scholarships = fetch_all("""
            SELECT s.id, s.title, s.amount, s.deadline, s.description,
                   d.name as donor_name,
                   ec.min_gpa, ec.required_major, ec.need_based, ec.criterion_text
            FROM scholarships s
            LEFT JOIN donors d ON s.donor_id = d.id
            LEFT JOIN eligibility_criteria ec ON s.id = ec.scholarship_id
            WHERE s.is_active = TRUE
            ORDER BY s.deadline ASC NULLS LAST
        """)
        
        # Add eligibility check for each scholarship
        if student_id:
            for sch in scholarships:
                eligible, reasons, _ = check_student_eligibility(student_id, sch['id'])
                sch['eligible'] = eligible
                sch['eligibility_reasons'] = reasons
        
        return scholarships
        
    except Exception as e:
        print(f"Error getting scholarships: {e}")
        traceback.print_exc()
        return []


# ============================================================
# SCHOLARSHIP CREATION/UPDATE FUNCTIONS
# ============================================================

def save_scholarship_with_criteria(donor_id, title, description, amount, deadline, 
                                   is_active, min_gpa, required_major, need_based, 
                                   criterion_text, scholarship_id=None):
    """
    Save scholarship with structured eligibility criteria
    Returns: (success: bool, scholarship_id: int, message: str)
    """
    try:
        conn = get_conn()
        with conn:
            with conn.cursor() as cur:
                if scholarship_id:
                    # Update existing scholarship
                    cur.execute("""
                        UPDATE scholarships 
                        SET title=%s, description=%s, amount=%s, deadline=%s, is_active=%s
                        WHERE id=%s AND donor_id=%s
                    """, (title, description, amount, deadline, is_active, scholarship_id, donor_id))
                    
                    # Delete old criteria
                    cur.execute("DELETE FROM eligibility_criteria WHERE scholarship_id=%s", 
                               (scholarship_id,))
                    
                    sch_id = scholarship_id
                    message = "Scholarship updated successfully"
                else:
                    # Create new scholarship
                    cur.execute("""
                        INSERT INTO scholarships 
                        (donor_id, title, description, amount, deadline, is_active, created_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        RETURNING id
                    """, (donor_id, title, description, amount, deadline, is_active, datetime.now()))
                    
                    result = cur.fetchone()
                    sch_id = result[0]
                    message = "Scholarship created successfully"
                
                # Insert eligibility criteria
                cur.execute("""
                    INSERT INTO eligibility_criteria 
                    (scholarship_id, criterion_text, min_gpa, required_major, need_based)
                    VALUES (%s, %s, %s, %s, %s)
                """, (sch_id, 
                      criterion_text if criterion_text else None, 
                      min_gpa if min_gpa else None, 
                      required_major if required_major and required_major != '' else None, 
                      need_based))
        
        conn.close()
        return True, sch_id, message
        
    except Exception as e:
        print(f"Error saving scholarship: {e}")
        traceback.print_exc()
        return False, None, f"Error: {e}"


# ============================================================
# AWARD CREATION & PAYMENT FUNCTIONS
# ============================================================

def create_award_record(application_id):
    """
    Create award record when application is approved
    This represents actual money commitment
    Returns: (success: bool, award_id: int, message: str)
    """
    try:
        # Get application details
        app = fetch_one("""
            SELECT a.*, s.amount 
            FROM applications a
            JOIN scholarships s ON a.scholarship_id = s.id
            WHERE a.id = %s
        """, (application_id,))
        
        if not app:
            return False, None, "Application not found"
        
        if app['status'] != 'approved':
            return False, None, "Application not approved"
        
        # Check if award already exists
        existing = fetch_one("SELECT id FROM awards WHERE application_id = %s", 
                           (application_id,))
        if existing:
            return False, existing['id'], "Award already exists"
        
        # Create award record
        conn = get_conn()
        with conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO awards 
                    (application_id, amount, award_date, payment_status, notes)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id
                """, (application_id, app['amount'], datetime.now().date(), 
                      'pending', 'Award created - pending payment processing'))
                
                result = cur.fetchone()
                award_id = result[0]
        
        conn.close()
        return True, award_id, "Award record created successfully"
        
    except Exception as e:
        print(f"Error creating award: {e}")
        traceback.print_exc()
        return False, None, f"Error: {e}"


def update_award_payment_status(award_id, status, payment_method=None, 
                                payment_reference=None, notes=None):
    """
    Update payment status for an award
    Status options: 'pending', 'processing', 'completed', 'failed', 'cancelled'
    """
    try:
        updates = ["payment_status = %s"]
        params = [status]
        
        if status == 'completed':
            updates.append("disbursement_date = %s")
            params.append(datetime.now().date())
        
        if payment_method:
            updates.append("payment_method = %s")
            params.append(payment_method)
        
        if payment_reference:
            updates.append("payment_reference = %s")
            params.append(payment_reference)
        
        if notes:
            updates.append("notes = CONCAT(COALESCE(notes, ''), %s)")
            params.append(f" | {notes}")
        
        params.append(award_id)
        
        query = f"""
            UPDATE awards 
            SET {', '.join(updates)}
            WHERE id = %s
        """
        
        execute(query, tuple(params))
        return True, "Payment status updated successfully"
        
    except Exception as e:
        print(f"Error updating payment status: {e}")
        traceback.print_exc()
        return False, f"Error: {e}"


def get_award_details(application_id):
    """
    Get award details for an application
    """
    try:
        award = fetch_one("""
            SELECT a.*, 
                   app.student_id,
                   s.first_name, s.last_name, s.email
            FROM awards a
            JOIN applications app ON a.application_id = app.id
            JOIN students s ON app.student_id = s.id
            WHERE a.application_id = %s
        """, (application_id,))
        return award
    except Exception as e:
        print(f"Error getting award details: {e}")
        traceback.print_exc()
        return None


# ============================================================
# APPLICATION FUNCTIONS (Enhanced)
# ============================================================

def submit_application_with_checks(student_id, scholarship_id, application_message):
    """
    Submit application with eligibility pre-check
    Returns: (success: bool, message: str)
    """
    try:
        # Check if already applied
        existing = fetch_one("""
            SELECT id FROM applications 
            WHERE student_id = %s AND scholarship_id = %s
        """, (student_id, scholarship_id))
        
        if existing:
            return False, "You have already applied for this scholarship"
        
        # Check eligibility
        eligible, reasons, criteria = check_student_eligibility(student_id, scholarship_id)
        
        # Note: We still allow application even if not eligible
        # The donor will make the final decision
        
        # Submit application
        execute("""
            INSERT INTO applications 
            (student_id, scholarship_id, status, application_message, date_applied)
            VALUES (%s, %s, %s, %s, %s)
        """, (student_id, scholarship_id, 'pending', application_message, datetime.now()))
        
        return True, "Application submitted successfully"
        
    except Exception as e:
        print(f"Error submitting application: {e}")
        traceback.print_exc()
        return False, f"Error: {e}"


def approve_application_and_create_award(application_id, scholarship_id):
    """
    Approve application and auto-reject others, then create award
    Returns: (success: bool, message: str)
    """
    try:
        conn = get_conn()
        with conn:
            with conn.cursor() as cur:
                # Approve selected application
                cur.execute("""
                    UPDATE applications 
                    SET status = 'approved', date_reviewed = %s 
                    WHERE id = %s
                """, (datetime.now(), application_id))
                
                # Reject all other applications for this scholarship
                cur.execute("""
                    UPDATE applications 
                    SET status = 'rejected', date_reviewed = %s 
                    WHERE scholarship_id = %s AND id != %s AND status = 'pending'
                """, (datetime.now(), scholarship_id, application_id))
        
        conn.close()
        
        # Create award record
        success, award_id, message = create_award_record(application_id)
        
        if success:
            return True, f"Application approved and award created (Award ID: {award_id})"
        else:
            return True, "Application approved but award creation failed: " + message
        
    except Exception as e:
        print(f"Error approving application: {e}")
        traceback.print_exc()
        return False, f"Error: {e}"


# ============================================================
# UTILITY FUNCTIONS
# ============================================================

def format_criteria_display(criteria):
    """
    Format eligibility criteria for display
    Returns formatted string
    """
    if not criteria:
        return "Open to all students"
    
    parts = []
    
    if criteria.get('min_gpa'):
        parts.append(f"GPA ≥ {criteria['min_gpa']}")
    
    if criteria.get('required_major') and criteria['required_major'] != 'Any Major':
        parts.append(f"{criteria['required_major']} major")
    
    if criteria.get('need_based'):
        parts.append("Financial need required")
    
    if criteria.get('criterion_text'):
        parts.append(criteria['criterion_text'])
    
    return ", ".join(parts) if parts else "No specific requirements"


def get_eligibility_icon(eligible, reasons):
    """
    Get emoji icon for eligibility status
    """
    if eligible:
        return '✅'
    elif reasons:
        return '⚠️'
    else:
        return '❓'

def ensure_default_admin():
    """Create default admin account if none exists"""
    try:
        admin_exists = fetch_one("SELECT id FROM system_users WHERE role = 'admin'")
        if not admin_exists:
            execute("""
                INSERT INTO system_users (username, password_hash, role)
                VALUES (%s, %s, %s)
            """, ('admin', hash_password('admin123'), 'admin'))
            print("✓ Default admin account created (username: admin, password: admin123)")
        else:
            print("✓ Admin account already exists")
    except Exception as e:
        print(f"Error creating default admin: {e}")
        traceback.print_exc()


# ============================================================
# THEME
# ============================================================
sg.theme_add_new('Professional', {
    'BACKGROUND': '#F5F5F5',
    'TEXT': '#212121',
    'INPUT': '#FFFFFF',
    'TEXT_INPUT': '#000000',
    'SCROLL': '#BDBDBD',
    'BUTTON': ('#FFFFFF', '#2196F3'),
    'PROGRESS': ('#01579B', '#90CAF9'),
    'BORDER': 1,
    'SLIDER_DEPTH': 0,
    'PROGRESS_DEPTH': 0
})
sg.theme('Professional')

# ============================================================
# AUTHENTICATION FUNCTIONS
# ============================================================
def authenticate_student(username, password):
    try:
        user = fetch_one("""
            SELECT su.id, su.username, s.id as student_id, s.profile_completed
            FROM student_users su
            LEFT JOIN students s ON s.student_user_id = su.id
            WHERE su.username = %s AND su.password_hash = %s
        """, (username, hash_password(password)))
        return user
    except Exception as e:
        print(f"Student auth error: {e}")
        traceback.print_exc()
        return None

def authenticate_donor(username, password):
    try:
        user = fetch_one("""
            SELECT du.id, du.username, d.id as donor_id, d.profile_completed
            FROM donor_users du
            LEFT JOIN donors d ON d.donor_user_id = du.id
            WHERE du.username = %s AND du.password_hash = %s
        """, (username, hash_password(password)))
        return user
    except Exception as e:
        print(f"Donor auth error: {e}")
        traceback.print_exc()
        return None

def authenticate_admin(username, password):
    try:
        user = fetch_one("""
            SELECT id, username, role
            FROM system_users
            WHERE username = %s AND password_hash = %s AND role = 'admin'
        """, (username, hash_password(password)))
        return user
    except Exception as e:
        print(f"Admin auth error: {e}")
        traceback.print_exc()
        return None

# ============================================================
# REGISTRATION FUNCTIONS
# ============================================================
def register_student(username, password):
    try:
        # Check if username exists
        existing = fetch_one("SELECT id FROM student_users WHERE username = %s", (username,))
        if existing:
            return False, "Username already exists!"
        
        # Create user account
        execute("INSERT INTO student_users (username, password_hash) VALUES (%s, %s)",
                (username, hash_password(password)))
        
        # Get the new user ID
        new_user = fetch_one("SELECT id FROM student_users WHERE username = %s", (username,))
        
        # Generate student code
        code = f"STUD-{new_user['id']:04d}"
        
        # Create empty profile
        execute("""
            INSERT INTO students (student_user_id, student_code, profile_completed) 
            VALUES (%s, %s, FALSE)
        """, (new_user['id'], code))
        
        return True, "Registration successful! Please login."
    except Exception as e:
        traceback.print_exc()
        return False, f"Error: {e}"

def register_donor(username, password):
    try:
        # Check if username exists
        existing = fetch_one("SELECT id FROM donor_users WHERE username = %s", (username,))
        if existing:
            return False, "Username already exists!"
        
        # Create user account
        execute("INSERT INTO donor_users (username, password_hash) VALUES (%s, %s)",
                (username, hash_password(password)))
        
        # Get the new user ID
        new_user = fetch_one("SELECT id FROM donor_users WHERE username = %s", (username,))
        
        # Generate donor code
        code = f"DONOR-{new_user['id']:04d}"
        
        # Create empty profile
        execute("""
            INSERT INTO donors (donor_user_id, donor_code, profile_completed) 
            VALUES (%s, %s, FALSE)
        """, (new_user['id'], code))
        
        return True, "Registration successful! Please login."
    except Exception as e:
        traceback.print_exc()
        return False, f"Error: {e}"

# ============================================================
# WINDOW: ROLE SELECTION (FIRST SCREEN)
# ============================================================
def create_role_selection_window():
    layout = [
        [sg.Text('SCHOLARSHIP FUNDING CENTER', 
                font=('Arial', 30, 'bold'), 
                text_color='#1976D2',
                justification='center', 
                pad=(0, 40))],
        
        [sg.Text('Select Your Role', 
                font=('Arial', 14), 
                text_color='#424242',
                justification='center', 
                pad=(0, 20))],
        
        [sg.Button('🎓 Login as Student', 
                  size=(20, 2), 
                  font=('Arial', 18, 'bold'),
                  button_color=('#FFFFFF', '#4CAF50'),
                  key='student_role')],
        
        [sg.Button('💼 Login as Donor', 
                  size=(20, 2), 
                  font=('Arial', 18, 'bold'),
                  button_color=('#FFFFFF', '#FF9800'),
                  key='donor_role')],
        
        [sg.Button('👤 Login as Admin', 
                  size=(20, 2), 
                  font=('Arial', 18, 'bold'),
                  button_color=('#FFFFFF', '#2196F3'),
                  key='admin_role')],
        
        [sg.Text('', size=(1, 2))],
        [sg.Button('Exit', size=(15, 1), button_color=('#FFFFFF', '#F44336'), key='exit_app')]
    ]
    
    return sg.Window('Scholarship System', layout, 
                    element_justification='center', size=(550, 600), finalize=True)

# ============================================================
# WINDOW: STUDENT LOGIN
# ============================================================
def create_student_login_window():
    layout = [
        [sg.Text('STUDENT LOGIN', 
                font=('Arial', 24, 'bold'), 
                text_color='#4CAF50',
                pad=(0, 20))],
        
        [sg.Frame('Login Credentials', [
            [sg.Text('Username:', size=(10,1)), 
             sg.Input(key='username', size=(30,1))],
            [sg.Text('Password:', size=(10,1)), 
             sg.Input(key='password', size=(30,1), password_char='●')],
            [sg.Text('', size=(1,1))],
            [sg.Button('Login', size=(13,1), button_color=('#FFFFFF', '#4CAF50'), bind_return_key=True),
             sg.Button('Register', size=(13,1), button_color=('#FFFFFF', '#2196F3'))]
        ], pad=(20,20))],
        
        [sg.Text('', key='status', size=(40,2), text_color='#F44336', justification='center')],
        [sg.Button('← Back', size=(10,1))]
    ]
    return sg.Window('Student Login', layout, element_justification='center', size=(450, 350), finalize=True)

# ============================================================
# WINDOW: DONOR LOGIN
# ============================================================
def create_donor_login_window():
    layout = [
        [sg.Text('DONOR LOGIN', 
                font=('Arial', 24, 'bold'), 
                text_color='#FF9800',
                pad=(0, 20))],
        
        [sg.Frame('Login Credentials', [
            [sg.Text('Username:', size=(10,1)), 
             sg.Input(key='username', size=(30,1))],
            [sg.Text('Password:', size=(10,1)), 
             sg.Input(key='password', size=(30,1), password_char='●')],
            [sg.Text('', size=(1,1))],
            [sg.Button('Login', size=(13,1), button_color=('#FFFFFF', '#FF9800'), bind_return_key=True),
             sg.Button('Register', size=(13,1), button_color=('#FFFFFF', '#2196F3'))]
        ], pad=(20,20))],
        
        [sg.Text('', key='status', size=(40,2), text_color='#F44336', justification='center')],
        [sg.Button('← Back', size=(10,1))]
    ]
    return sg.Window('Donor Login', layout, element_justification='center', size=(450, 350), finalize=True)

# ============================================================
# WINDOW: STUDENT REGISTRATION
# ============================================================
def create_student_registration_window():
    layout = [
        [sg.Text('STUDENT REGISTRATION', 
                font=('Arial', 22, 'bold'), 
                text_color='#4CAF50',
                pad=(0, 15))],
        
        [sg.Text('Create your student account', 
                font=('Arial', 10), 
                text_color='#757575',
                pad=(0, 5))],
        
        [sg.Frame('Account Information', [
            [sg.Text('Username*:', size=(18,1)), 
             sg.Input(key='username', size=(28,1))],
            [sg.Text('Password*:', size=(18,1)), 
             sg.Input(key='password', size=(28,1), password_char='●')],
            [sg.Text('Confirm Password*:', size=(18,1)), 
             sg.Input(key='confirm', size=(28,1), password_char='●')],
            [sg.Text('', size=(1,1))],
            [sg.Text('• Password must be at least 6 characters', 
                    font=('Arial', 8, 'italic'), text_color='#757575')],
            [sg.Text('• You will complete your profile after registration', 
                    font=('Arial', 8, 'italic'), text_color='#757575')],
        ], pad=(20,15))],
        
        [sg.Text('', size=(1,1))],
        [sg.Button('Create Account', size=(18,1), 
                  button_color=('#FFFFFF', '#4CAF50'), 
                  key='register', bind_return_key=True),
         sg.Button('Cancel', size=(15,1), button_color=('#FFFFFF', '#9E9E9E'))],
        
        [sg.Text('', key='status', size=(48,2), text_color='#F44336', justification='center')]
    ]
    return sg.Window('Student Registration', layout, 
                    element_justification='center', size=(520, 420), 
                    finalize=True, modal=True)

# ============================================================
# WINDOW: DONOR REGISTRATION
# ============================================================
def create_donor_registration_window():
    layout = [
        [sg.Text('DONOR REGISTRATION', 
                font=('Arial', 22, 'bold'), 
                text_color='#FF9800',
                pad=(0, 15))],
        
        [sg.Text('Create your donor account', 
                font=('Arial', 10), 
                text_color='#757575',
                pad=(0, 5))],
        
        [sg.Frame('Account Information', [
            [sg.Text('Username*:', size=(18,1)), 
             sg.Input(key='username', size=(28,1))],
            [sg.Text('Password*:', size=(18,1)), 
             sg.Input(key='password', size=(28,1), password_char='●')],
            [sg.Text('Confirm Password*:', size=(18,1)), 
             sg.Input(key='confirm', size=(28,1), password_char='●')],
            [sg.Text('', size=(1,1))],
            [sg.Text('• Password must be at least 6 characters', 
                    font=('Arial', 8, 'italic'), text_color='#757575')],
            [sg.Text('• You will complete your profile after registration', 
                    font=('Arial', 8, 'italic'), text_color='#757575')],
        ], pad=(20,15))],
        
        [sg.Text('', size=(1,1))],
        [sg.Button('Create Account', size=(18,1), 
                  button_color=('#FFFFFF', '#FF9800'), 
                  key='register', bind_return_key=True),
         sg.Button('Cancel', size=(15,1), button_color=('#FFFFFF', '#9E9E9E'))],
        
        [sg.Text('', key='status', size=(48,2), text_color='#F44336', justification='center')]
    ]
    return sg.Window('Donor Registration', layout, 
                    element_justification='center', size=(520, 420), 
                    finalize=True, modal=True)

# ============================================================
# WINDOW: ADMIN LOGIN
# ============================================================
def create_admin_login_window():
    layout = [
        [sg.Text('ADMIN LOGIN', 
                font=('Arial', 24, 'bold'), 
                text_color='#2196F3',
                pad=(0, 20))],
        
        [sg.Frame('Administrator Credentials', [
            [sg.Text('Username:', size=(10,1)), 
             sg.Input(key='username', size=(30,1))],
            [sg.Text('Password:', size=(10,1)), 
             sg.Input(key='password', size=(30,1), password_char='●')],
            [sg.Text('', size=(1,1))],
            [sg.Button('Login', size=(28,1), button_color=('#FFFFFF', '#2196F3'), bind_return_key=True)]
        ], pad=(20,20))],
        
        [sg.Text('', key='status', size=(40,2), text_color='#F44336', justification='center')],
        [sg.Text('Default: username=admin, password=admin123', 
                font=('Arial', 9, 'italic'), text_color='#757575')],
        [sg.Button('← Back', size=(10,1))]
    ]
    return sg.Window('Admin Login', layout, element_justification='center', size=(450, 370), finalize=True)

# ============================================================
# WINDOW: STUDENT HOME MENU
# ============================================================
def create_student_home_window():
    global CURRENT_USER
    try:
        student = fetch_one("SELECT * FROM students WHERE student_user_id = %s", (CURRENT_USER['id'],))
        name = f"{student['first_name']} {student['last_name']}" if student and student['first_name'] else "Student"
    except:
        name = "Student"
    
    layout = [
        [sg.Text('STUDENT PORTAL', 
                font=('Arial', 24, 'bold'), 
                text_color='#4CAF50',
                pad=(0, 20))],
        
        [sg.Text(f'Welcome, {name}!', 
                font=('Arial', 13), 
                text_color='#424242',
                pad=(0, 10))],
        
        [sg.Frame('My Dashboard', [
            [sg.Button('🎓 Browse Scholarships', 
                      size=(40, 2), 
                      font=('Arial', 12, 'bold'),
                      button_color=('#FFFFFF', '#4CAF50'),
                      key='browse_scholarships')],
            
            [sg.Button('📝 My Applications', 
                      size=(40, 2), 
                      font=('Arial', 12, 'bold'),
                      button_color=('#FFFFFF', '#2196F3'),
                      key='my_applications')],
            
            [sg.Button('👤 My Profile', 
                      size=(40, 2), 
                      font=('Arial', 12, 'bold'),
                      button_color=('#FFFFFF', '#9E9E9E'),
                      key='my_profile')],
        ], pad=(20,20))],
        
        [sg.Text('', size=(1,2))],
        [sg.Button('Logout', size=(15,1), button_color=('#FFFFFF', '#FF9800')),
         sg.Button('Exit Program', size=(15,1), button_color=('#FFFFFF', '#F44336'))]
    ]
    return sg.Window('Student Home', layout, element_justification='center', size=(500, 480), finalize=True, modal=False)

# ============================================================
# WINDOW: DONOR HOME MENU
# ============================================================
def create_donor_home_window():
    global CURRENT_USER
    try:
        donor = fetch_one("SELECT * FROM donors WHERE donor_user_id = %s", (CURRENT_USER['id'],))
        name = donor['name'] if donor and donor['name'] else "Donor"
    except:
        name = "Donor"
    
    layout = [
        [sg.Text('DONOR PORTAL', 
                font=('Arial', 24, 'bold'), 
                text_color='#FF9800',
                pad=(0, 20))],
        
        [sg.Text(f'Welcome, {name}!', 
                font=('Arial', 13), 
                text_color='#424242',
                pad=(0, 10))],
        
        [sg.Frame('My Dashboard', [
            [sg.Button('➕ Create Scholarship', 
                      size=(40, 2), 
                      font=('Arial', 12, 'bold'),
                      button_color=('#FFFFFF', '#4CAF50'),
                      key='create_scholarship')],
            
            [sg.Button('🎓 My Scholarships', 
                      size=(40, 2), 
                      font=('Arial', 12, 'bold'),
                      button_color=('#FFFFFF', '#FF9800'),
                      key='my_scholarships')],
            
            [sg.Button('📋 View Applicants', 
                      size=(40, 2), 
                      font=('Arial', 12, 'bold'),
                      button_color=('#FFFFFF', '#2196F3'),
                      key='view_applicants')],
            [sg.Button('💰 View Awards & Payments', 
                      size=(40, 2), 
                      font=('Arial', 12, 'bold'),
                      button_color=('#FFFFFF', '#9C27B0'),
                      key='view_awards')],

            [sg.Button('👤 My Profile', 
                      size=(40, 2), 
                      font=('Arial', 12, 'bold'),
                      button_color=('#FFFFFF', '#9E9E9E'),
                      key='my_profile')],
        ], pad=(20,20))],
        
        [sg.Text('', size=(1,2))],
        [sg.Button('Logout', size=(15,1), button_color=('#FFFFFF', "#E0A91D"))
         ,sg.Button('Exit Program', size=(15,1), button_color=('#FFFFFF', '#F44336'))]
    ]
    return sg.Window('Donor Home', layout, element_justification='center', size=(500, 650), finalize=True, modal=False)

# ============================================================
# WINDOW: ADMIN HOME MENU
# ============================================================
def create_admin_home_window():
    layout = [
        [sg.Text('ADMIN DASHBOARD', 
                font=('Arial', 24, 'bold'), 
                text_color='#2196F3',
                pad=(0, 20))],
        
        [sg.Text('Full System Access', 
                font=('Arial', 12), 
                text_color='#424242',
                pad=(0, 10))],
        
        [sg.Frame('User Management', [
            [sg.Button('👥 Manage Students', size=(35, 2), font=('Arial', 11, 'bold'),
                      button_color=('#FFFFFF', '#4CAF50'), key='manage_students')],
            [sg.Button('💼 Manage Donors', size=(35, 2), font=('Arial', 11, 'bold'),
                      button_color=('#FFFFFF', '#FF9800'), key='manage_donors')],
        ], pad=(15,10))],
        
        [sg.Frame('Content Management', [
            [sg.Button('🎓 Manage Scholarships', size=(35, 2), font=('Arial', 11, 'bold'),
                      button_color=('#FFFFFF', '#2196F3'), key='manage_scholarships')],
            [sg.Button('📝 Manage Applications', size=(35, 2), font=('Arial', 11, 'bold'),
                      button_color=('#FFFFFF', '#9C27B0'), key='manage_applications')],
        ], pad=(15,10))],
        
        [sg.Frame('Reports', [
            [sg.Button('📊 Dashboard & Statistics', size=(35, 2), font=('Arial', 11, 'bold'),
                      button_color=('#FFFFFF', '#00BCD4'), key='dashboard')],
        ], pad=(15,10))],
        
        [sg.Text('', size=(1,1))],
        [sg.Button('Logout', size=(15,1), button_color=('#FFFFFF', '#F44336'))]
    ]
    return sg.Window('Admin Dashboard', layout, element_justification='center', size=(500, 650), finalize=True, modal=False)

"""
PATCH 3B: ENHANCED WINDOW FUNCTIONS - STUDENT WINDOWS
Replace your existing student window functions with these enhanced versions
"""

# ============================================================
# ENHANCED: BROWSE SCHOLARSHIPS WINDOW
# ============================================================

def create_enhanced_browse_scholarships_window():
    """
    Enhanced browse scholarships with eligibility indicators
    Replaces: create_browse_scholarships_window()
    """
    global CURRENT_USER
    
    try:
        # Get current student
        student = fetch_one("SELECT id FROM students WHERE student_user_id = %s", 
                           (CURRENT_USER['id'],))
        
        # Get scholarships with eligibility info
        if student:
            scholarships = get_all_scholarships_with_eligibility(student['id'])
        else:
            scholarships = get_all_scholarships_with_eligibility()
        
        if not scholarships:
            data = [["No scholarships available"]]
            headings = ["Message"]
        else:
            data = []
            for sch in scholarships:
                deadline_str = sch['deadline'].strftime('%Y-%m-%d') if sch['deadline'] else 'No deadline'
                
                # Eligibility indicator
                if student:
                    eligibility_icon = get_eligibility_icon(
                        sch.get('eligible', False), 
                        sch.get('eligibility_reasons', [])
                    )
                else:
                    eligibility_icon = '❓'
                
                # Build requirements string from criteria
                req_parts = []
                if sch.get('min_gpa'):
                    req_parts.append(f"GPA≥{sch['min_gpa']}")
                if sch.get('required_major') and sch['required_major'] != 'Any Major':
                    req_parts.append(sch['required_major'][:15])
                if sch.get('need_based'):
                    req_parts.append("Need-based")
                requirements = ", ".join(req_parts) if req_parts else "Open to all"
                
                data.append([
                    eligibility_icon,
                    sch['title'][:35],
                    f"${float(sch['amount']):,.2f}",
                    deadline_str,
                    requirements[:40]
                ])
            
            headings = ['Match', 'Scholarship', 'Amount', 'Deadline', 'Requirements']
    
    except Exception as e:
        print(f"Error loading scholarships: {e}")
        traceback.print_exc()
        data = [[f"Error: {e}"]]
        headings = ["Error"]
        scholarships = []
    
    layout = [
        [sg.Text('SCHOLARSHIP OPPORTUNITIES',
                 font=('Arial', 22, 'bold'),
                 text_color='#4CAF50',
                 pad=(0, 15))],
        
        [sg.Text('Browse scholarships and see which ones you qualify for',
                 font=('Arial', 11),
                 text_color='#757575',
                 pad=(0, 5))],
        
        [sg.Text('✅ = You meet all requirements | ⚠️ = Check requirements carefully | ❓ = Complete your profile', 
                font=('Arial', 9, 'italic'), 
                text_color='#1976D2',
                pad=(0, 10))],
        
        [sg.Table(
            values=data,
            headings=headings,
            key='scholarship_table',
            num_rows=12,
            expand_x=True,
            expand_y=True,
            justification='left',
            enable_events=True,
            select_mode=sg.TABLE_SELECT_MODE_BROWSE,
            col_widths=[6, 28, 12, 12, 35],
            alternating_row_color='#F5F5F5',
            background_color='#FFFFFF',
            header_background_color='#4CAF50',
            header_text_color='#FFFFFF'
        )],
        
        [sg.Text('', size=(1,1))],
        
        [sg.Button('View Details', size=(18,1), button_color=('#FFFFFF', '#2196F3'), key='view_scholarship'),
         sg.Button('Check Eligibility', size=(18,1), button_color=('#FFFFFF', '#9C27B0'), key='check_eligibility'),
         sg.Button('Apply Now', size=(18,1), button_color=('#FFFFFF', '#4CAF50'), key='apply_now'),
         sg.Button('← Back', size=(12,1), button_color=('#FFFFFF', '#9E9E9E'), key='back')]
    ]
    
    window = sg.Window('Browse Scholarships', layout, size=(1050, 600), finalize=True, modal=False)
    window.metadata = {'scholarships': scholarships}
    return window


# ============================================================
# ENHANCED: SCHOLARSHIP DETAILS WINDOW
# ============================================================

def create_enhanced_scholarship_details_window(scholarship_id):
    """
    Enhanced scholarship details with structured criteria display
    """
    global CURRENT_USER
    
    try:
        # Get scholarship with criteria
        sch = fetch_one("""
            SELECT s.*, d.name as donor_name,
                   ec.min_gpa, ec.required_major, ec.need_based, ec.criterion_text
            FROM scholarships s
            LEFT JOIN donors d ON s.donor_id = d.id
            LEFT JOIN eligibility_criteria ec ON s.id = ec.scholarship_id
            WHERE s.id = %s
        """, (scholarship_id,))
        
        if not sch:
            sg.popup_error("Scholarship not found!", title="Error")
            return None
        
        # Get student eligibility
        student = fetch_one("SELECT id FROM students WHERE student_user_id = %s", 
                           (CURRENT_USER['id'],))
        
        if student:
            eligible, reasons, _ = check_student_eligibility(student['id'], scholarship_id)
        else:
            eligible = None
            reasons = []
        
        deadline_str = sch['deadline'].strftime('%B %d, %Y') if sch['deadline'] else 'No deadline'
        
        # Build eligibility section
        eligibility_text = ""
        if eligible is not None:
            if eligible:
                eligibility_text = "✅ You meet all requirements for this scholarship!"
            else:
                eligibility_text = "⚠️ You may not meet all requirements:\n" + "\n".join(f"  • {r}" for r in reasons)
        else:
            eligibility_text = "❓ Complete your profile to check eligibility"
        
        # Format criteria for display
        criteria_display = format_criteria_display({
            'min_gpa': sch.get('min_gpa'),
            'required_major': sch.get('required_major'),
            'need_based': sch.get('need_based'),
            'criterion_text': sch.get('criterion_text')
        })
        
        layout = [
            [sg.Text('SCHOLARSHIP DETAILS', 
                    font=('Arial', 20, 'bold'), 
                    text_color='#4CAF50',
                    pad=(0, 15))],
            
            [sg.Frame('Basic Information', [
                [sg.Text(f"Title: {sch['title']}", font=('Arial', 13, 'bold'))],
                [sg.Text(f"Donor: {sch['donor_name'] or 'Anonymous'}", font=('Arial', 11))],
                [sg.Text(f"Amount: ${float(sch['amount']):,.2f}", font=('Arial', 11))],
                [sg.Text(f"Deadline: {deadline_str}", font=('Arial', 11))],
            ], pad=(15, 10))],
            
            [sg.Frame('Description', [
                [sg.Multiline(sch['description'] or 'No description provided', 
                            size=(70, 5), 
                            disabled=True, 
                            text_color='#000000',
                            background_color='#F5F5F5')]  # ✅ FIXED: removed disabled_readonly_background_color
            ], pad=(15, 10))],
            
            [sg.Frame('Eligibility Requirements', [
                [sg.Text(criteria_display, size=(70, 3), text_color='#1976D2')],
            ], pad=(15, 10))],
            
            [sg.Frame('Your Eligibility Status', [
                [sg.Text(eligibility_text, 
                        size=(70, 3), 
                        text_color='#4CAF50' if eligible else '#F57C00')]
            ], pad=(15, 10))],
            
            [sg.Text('', size=(1,1))],
            
            [sg.Button('Apply Now', key='apply_now', 
                      size=(18,1),
                      button_color=('#FFFFFF', '#4CAF50')),
             sg.Button('← Back', key='back', 
                      size=(15,1),
                      button_color=('#FFFFFF', '#9E9E9E'))],
            
            [sg.Text('Note: You can still apply even if you don\'t meet all requirements. The donor will review all applications.', 
                    font=('Arial', 8, 'italic'), 
                    text_color='#757575')]
        ]
        
        window = sg.Window('Scholarship Details', layout, 
                          size=(800, 650), finalize=True, modal=False)
        window.metadata = {'scholarship_id': scholarship_id}
        return window
    
    except Exception as e:
        sg.popup_error(f"Error loading scholarship details:\n{e}", title="Error")
        traceback.print_exc()
        return None


# ============================================================
# ENHANCED: APPLY FOR SCHOLARSHIP WINDOW
# ============================================================

def create_enhanced_apply_scholarship_window(scholarship_id):
    """
    Enhanced application window with eligibility warning
    Replaces: create_apply_scholarship_window()
    """
    global CURRENT_USER
    
    try:
        # Get scholarship with criteria
        sch = get_scholarship_with_criteria(scholarship_id)
        
        if not sch:
            sg.popup_error('Scholarship not found!', title='Error')
            return None
        
        # Get student and check eligibility
        student = fetch_one("SELECT id FROM students WHERE student_user_id = %s", 
                           (CURRENT_USER['id'],))
        
        if not student:
            sg.popup_error('Please complete your profile first!', title='Error')
            return None
        
        # Check if already applied
        existing = fetch_one("""
            SELECT id FROM applications 
            WHERE student_id = %s AND scholarship_id = %s
        """, (student['id'], scholarship_id))
        
        already_applied = existing is not None
        
        # Check eligibility
        eligible, reasons, _ = check_student_eligibility(student['id'], scholarship_id)
        
        deadline_str = sch['deadline'].strftime('%B %d, %Y') if sch['deadline'] else 'No deadline'
        
        # Build eligibility warning
        if not eligible and reasons:
            eligibility_warning = "⚠️ WARNING: You may not meet all requirements:\n" + "\n".join(f"  • {r}" for r in reasons)
            eligibility_color = '#F57C00'
        elif eligible:
            eligibility_warning = "✅ You meet all requirements!"
            eligibility_color = '#4CAF50'
        else:
            eligibility_warning = ""
            eligibility_color = '#757575'
        
    except Exception as e:
        print(f"Error loading scholarship: {e}")
        traceback.print_exc()
        return None
    
    layout = [
        [sg.Text('APPLY FOR SCHOLARSHIP', 
                font=('Arial', 20, 'bold'), 
                text_color='#4CAF50',
                pad=(0, 15))],
        
        [sg.Frame('Scholarship Information', [
            [sg.Text(f"Title: {sch['title']}", font=('Arial', 12, 'bold'))],
            [sg.Text(f"Donor: {sch['donor_name'] or 'Anonymous'}")],
            [sg.Text(f"Amount: ${float(sch['amount']):,.2f}")],
            [sg.Text(f"Deadline: {deadline_str}")],
        ], pad=(15,10))],
        
        [sg.Frame('Eligibility Check', [
            [sg.Text(eligibility_warning if eligibility_warning else "You can apply for this scholarship", 
                    size=(65, 3),
                    text_color=eligibility_color)],
            [sg.Text('Note: You can still apply even if you don\'t meet all requirements.', 
                    font=('Arial', 8, 'italic'), 
                    text_color='#757575')]
        ], pad=(15,10))],
        
        [sg.Frame('Your Application Statement', [
            [sg.Text('Tell the donor why you deserve this scholarship:', 
                    font=('Arial', 10, 'bold'))],
            [sg.Text('Include: Your goals, achievements, why you need this scholarship, and how it will help you', 
                    font=('Arial', 9, 'italic'), 
                    text_color='#757575')],
            [sg.Multiline(
                size=(70, 12),
                key='application_message',
                disabled=already_applied,
                default_text='' if not already_applied else 'You have already applied for this scholarship.',
                background_color='#FFFFFF' if not already_applied else '#F5F5F5'
            )],
        ], pad=(15,10))],
        
        [sg.Text('', size=(1,1))],
        
        [sg.Button('Submit Application', size=(18,1), 
                  button_color=('#FFFFFF', '#4CAF50'), 
                  key='submit',
                  disabled=already_applied),
         sg.Button('Cancel', size=(15,1), 
                  button_color=('#FFFFFF', '#9E9E9E'))],
        
        [sg.Text('', key='status', size=(70,2), 
                text_color='#F44336', justification='center')]
    ]
    
    window = sg.Window('Apply for Scholarship', layout, 
                      size=(800, 700), finalize=True, modal=False)
    window.metadata = {'scholarship_id': scholarship_id}
    return window


# ============================================================
# NEW: VIEW AWARD DETAILS WINDOW (FOR STUDENTS)
# ============================================================

def create_view_award_window(application_id):
    """
    Window for viewing award details
    """
    try:
        award = get_award_details(application_id)
        
        if not award:
            sg.popup_ok('No award record found for this application.', 
                       title='No Award')
            return None
        
        # Format payment status
        status_map = {
            'pending': ('🟡 Pending', 'Your award is confirmed but payment has not been processed yet'),
            'processing': ('🟠 Processing', 'Your payment is currently being processed'),
            'completed': ('🟢 Completed', 'Payment has been successfully sent to you'),
            'failed': ('🔴 Failed', 'There was an issue with payment. Please contact support'),
            'cancelled': ('⚫ Cancelled', 'This award has been cancelled')
        }
        
        status_text, status_desc = status_map.get(
            award['payment_status'], 
            ('❓ Unknown', 'Status unknown')
        )
        
        disbursement_text = award['disbursement_date'].strftime('%B %d, %Y') if award['disbursement_date'] else 'Not yet disbursed'
        
        layout = [
            [sg.Text('🏆 AWARD DETAILS', 
                    font=('Arial', 20, 'bold'), 
                    text_color='#4CAF50',
                    pad=(0, 15))],
            
            [sg.Frame('Award Information', [
                [sg.Text(f"Award Amount: ${float(award['amount']):,.2f}", 
                        font=('Arial', 14, 'bold'),
                        text_color='#4CAF50')],
                [sg.Text(f"Award Date: {award['award_date'].strftime('%B %d, %Y')}")],
                [sg.Text('')],
                [sg.Text(f"Payment Status: {status_text}", font=('Arial', 12, 'bold'))],
                [sg.Text(status_desc, text_color='#757575')],
            ], pad=(15, 10))],
            
            [sg.Frame('Payment Details', [
                [sg.Text(f"Disbursement Date: {disbursement_text}")],
                [sg.Text(f"Payment Method: {award['payment_method'] or 'Not specified'}")],
                [sg.Text(f"Reference Number: {award['payment_reference'] or 'N/A'}")],
            ], pad=(15, 10))],
            
            [sg.Frame('Notes', [
                [sg.Multiline(award['notes'] or 'No additional notes', 
                            size=(60, 4), 
                            disabled=True,
                            text_color='#000000',
                            background_color='#F5F5F5')]  # ✅ FIXED: Changed parameter name
            ], pad=(15, 10))],
            
            [sg.Text('', size=(1,1))],
            [sg.Button('Close', size=(15,1), button_color=('#FFFFFF', '#9E9E9E'))]
        ]
        
        window = sg.Window('Award Details', layout, 
                          size=(700, 500), finalize=True, modal=True)
        return window
        
    except Exception as e:
        sg.popup_error(f'Error loading award details:\n{e}', title='Error')
        traceback.print_exc()
        return None
# ============================================================
# WINDOW: APPLY FOR SCHOLARSHIP (STUDENT)
# ============================================================
def create_apply_scholarship_window(scholarship_id):
    global CURRENT_USER
    
    try:
        # Get scholarship details
        scholarship = fetch_one("""
            SELECT s.*, d.name as donor_name
            FROM scholarships s
            LEFT JOIN donors d ON s.donor_id = d.id
            WHERE s.id = %s
        """, (scholarship_id,))
        
        if not scholarship:
            sg.popup_error('Scholarship not found!', title='Error')
            return None
        
        # Check if already applied
        student = fetch_one("SELECT id FROM students WHERE student_user_id = %s", (CURRENT_USER['id'],))
        if student:
            existing = fetch_one("""
                SELECT id FROM applications 
                WHERE student_id = %s AND scholarship_id = %s
            """, (student['id'], scholarship_id))
            
            if existing:
                already_applied = True
            else:
                already_applied = False
        else:
            already_applied = False
        
        deadline_str = scholarship['deadline'].strftime('%B %d, %Y') if scholarship['deadline'] else 'No deadline'
        
    except Exception as e:
        print(f"Error loading scholarship: {e}")
        traceback.print_exc()
        return None
    
    layout = [
        [sg.Text('APPLY FOR SCHOLARSHIP', 
                font=('Arial', 20, 'bold'), 
                text_color='#4CAF50',
                pad=(0, 15))],
        
        [sg.Frame('Scholarship Information', [
            [sg.Text(f"Title: {scholarship['title']}", font=('Arial', 12, 'bold'))],
            [sg.Text(f"Donor: {scholarship['donor_name']}")],
            [sg.Text(f"Amount: ${float(scholarship['amount']):,.2f}")],
            [sg.Text(f"Deadline: {deadline_str}")],
        ], pad=(15,10))],
        
        [sg.Frame('Your Application', [
            [sg.Text('Application Message / Statement of Purpose:', font=('Arial', 10, 'bold'))],
            [sg.Multiline(
                size=(70, 12),
                key='application_message',
                disabled=already_applied,
                default_text='Tell the donor why you deserve this scholarship...' if not already_applied else 'You have already applied for this scholarship.'
            )],
        ], pad=(15,10))],
        
        [sg.Text('', size=(1,1))],
        [sg.Button('Submit Application', size=(18,1), 
                  button_color=('#FFFFFF', '#4CAF50'), 
                  key='submit',
                  disabled=already_applied),
         sg.Button('Cancel', size=(15,1), button_color=('#FFFFFF', '#9E9E9E'))],
        
        [sg.Text('', key='status', size=(70,2), text_color='#F44336', justification='center')]
    ]
    
    window = sg.Window('Apply for Scholarship', layout, 
                      size=(750, 650), finalize=True, modal=False)
    window.metadata = {'scholarship_id': scholarship_id}
    return window

# ============================================================
# WINDOW: MY APPLICATIONS (STUDENT)
# ============================================================
def create_my_applications_window():
    global CURRENT_USER
    
    try:
        student = fetch_one("SELECT id FROM students WHERE student_user_id = %s", (CURRENT_USER['id'],))
        
        if not student:
            data = [["Please complete your profile first"]]
            headings = ["Message"]
        else:
            applications = fetch_all("""
                SELECT a.id, s.title, s.amount, a.status, a.date_applied, a.date_reviewed,
                       d.name as donor_name
                FROM applications a
                JOIN scholarships s ON a.scholarship_id = s.id
                LEFT JOIN donors d ON s.donor_id = d.id
                WHERE a.student_id = %s
                ORDER BY a.date_applied DESC
            """, (student['id'],))
            
            if not applications:
                data = [["No applications yet. Browse scholarships to apply!"]]
                headings = ["Message"]
            else:
                data = []
                for app in applications:
                    applied_date = app['date_applied'].strftime('%Y-%m-%d') if app['date_applied'] else 'N/A'
                    status_display = app['status'].upper() if app['status'] else 'PENDING'
                    
                    data.append([
                        str(app['id']),
                        app['title'][:35],
                        f"${float(app['amount']):,.2f}",
                        status_display,
                        applied_date,
                        app['donor_name'][:25] if app['donor_name'] else 'Anonymous'
                    ])
                headings = ['ID', 'Scholarship', 'Amount', 'Status', 'Applied', 'Donor']
    
    except Exception as e:
        print(f"Error loading applications: {e}")
        traceback.print_exc()
        data = [[f"Error: {e}"]]
        headings = ["Error"]
    
    layout = [
        [sg.Text('MY APPLICATIONS', 
                font=('Arial', 20, 'bold'), 
                text_color='#2196F3',
                pad=(0, 15))],
        
        [sg.Text('Track Your Scholarship Applications', 
                font=('Arial', 11), 
                text_color='#757575',
                pad=(0, 5))],
        
        [sg.Table(
            values=data,
            headings=headings,
            font=('Arial', 11),
            row_height=26,
            expand_x=True,
            expand_y=True,
            auto_size_columns=False,
            col_widths=[5, 30, 12, 12, 12, 22],
            justification='left',
            num_rows=12,
            key='applications_table',
            enable_events=True,
            select_mode=sg.TABLE_SELECT_MODE_BROWSE,
            background_color='#FFFFFF',
            text_color='#000000',
            alternating_row_color='#F5F5F5',
            header_background_color='#2196F3',
            header_text_color='#FFFFFF'
        )],
        
        [sg.Text('', size=(1,1))],
[
         sg.Button('← Back', size=(15,1), button_color=('#FFFFFF', '#9E9E9E'))]
    ]
    
    return sg.Window('My Applications', layout, 
                    size=(850, 550), finalize=True, modal=False)


# ============================================================
# ENHANCED: CREATE/EDIT SCHOLARSHIP WINDOW
# ============================================================

def create_enhanced_scholarship_window(scholarship_id=None):
    """
    Enhanced scholarship creation with structured eligibility criteria
    Replaces: create_create_scholarship_window()
    """
    # Load existing scholarship if updating
    existing = None
    criteria = None
    
    if scholarship_id:
        try:
            existing = fetch_one("SELECT * FROM scholarships WHERE id = %s", (scholarship_id,))
            criteria = fetch_one("SELECT * FROM eligibility_criteria WHERE scholarship_id = %s", 
                               (scholarship_id,))
        except Exception as e:
            print(f"Error loading scholarship: {e}")
    
    # Pre-fill values
    title_val = existing['title'] if existing else ''
    amount_val = str(existing['amount']) if existing else ''
    deadline_val = existing['deadline'].strftime('%Y-%m-%d') if existing and existing['deadline'] else ''
    desc_val = existing['description'] if existing else ''
    is_active_val = existing['is_active'] if existing else True
    
    # Eligibility criteria fields
    min_gpa_val = str(criteria['min_gpa']) if criteria and criteria['min_gpa'] else ''
    required_major_val = criteria['required_major'] if criteria and criteria['required_major'] else ''
    need_based_val = criteria['need_based'] if criteria else False
    criterion_text_val = criteria['criterion_text'] if criteria and criteria['criterion_text'] else ''
    
    # Common majors for dropdown
    majors = ['', 'Computer Science', 'Engineering', 'Business Administration', 
              'Nursing', 'Education', 'Biology', 'Mathematics', 'Psychology', 
              'Communications', 'Arts', 'Any Major']
    
    window_title = 'UPDATE SCHOLARSHIP' if scholarship_id else 'CREATE NEW SCHOLARSHIP'
    button_text = 'Update Scholarship' if scholarship_id else 'Create Scholarship'
    
    layout = [
        [sg.Text(window_title, 
                font=('Arial', 20, 'bold'), 
                text_color='#FF9800',
                pad=(0, 15))],
        
        [sg.Text('Fill in the scholarship details with structured eligibility requirements', 
                font=('Arial', 10), 
                text_color='#757575',
                pad=(0, 5))],
        
        [sg.Frame('Basic Information', [
            [sg.Text('Scholarship Title*:', size=(18,1)), 
             sg.Input(default_text=title_val, key='title', size=(50,1))],
            
            [sg.Text('Amount ($)*:', size=(18,1)), 
             sg.Input(default_text=amount_val, key='amount', size=(20,1))],
            
            [sg.Text('Deadline (YYYY-MM-DD):', size=(18,1)), 
             sg.Input(default_text=deadline_val, key='deadline', size=(20,1)),
             sg.Text('(Optional)', font=('Arial', 8, 'italic'), text_color='#757575')],
            
            [sg.Text('Status:', size=(18,1)),
             sg.Radio('Active', 'status', key='active', default=is_active_val),
             sg.Radio('Inactive', 'status', key='inactive', default=not is_active_val)],
        ], pad=(15,10))],
        
        [sg.Frame('Description', [
            [sg.Text('Describe the purpose and goals of this scholarship:', 
                    font=('Arial', 9))],
            [sg.Multiline(size=(70, 5), key='description', default_text=desc_val)],
        ], pad=(15,10))],
        
        [sg.Frame('Eligibility Criteria (Structured Requirements)', [
            [sg.Text('These criteria will be used to help students find scholarships they qualify for', 
                    font=('Arial', 9, 'italic'), text_color='#1976D2')],
            
            [sg.Text('', size=(1,1))],
            
            [sg.Text('Required Major/Program:', size=(20,1)), 
             sg.Combo(majors, default_value=required_major_val, key='required_major', 
                     size=(30,1), readonly=False),
             sg.Text('(Leave empty or select "Any Major" for no restriction)', 
                    font=('Arial', 8, 'italic'), text_color='#757575')],
            
            [sg.Text('Minimum GPA:', size=(20,1)), 
             sg.Input(default_text=min_gpa_val, key='min_gpa', size=(10,1)),
             sg.Text('(e.g., 3.50 - Leave empty for no GPA requirement)', 
                    font=('Arial', 8, 'italic'), text_color='#757575')],
            
            [sg.Checkbox('Financial Need Required', key='need_based', default=need_based_val,
                        text_color='#424242'),
             sg.Text('Check if student must demonstrate financial need', 
                    font=('Arial', 8, 'italic'), text_color='#757575')],
            
            [sg.Text('', size=(1,1))],
            
            [sg.Text('Additional Text Requirements:', font=('Arial', 10, 'bold'))],
            [sg.Text('(e.g., "Must be US citizen", "Community service required", etc.)', 
                    font=('Arial', 8, 'italic'), text_color='#757575')],
            [sg.Multiline(size=(70, 4), key='criterion_text', default_text=criterion_text_val)],
        ], pad=(15,10))],
        
        [sg.Text('', size=(1,1))],
        
        [sg.Button(button_text, size=(18,1), 
                  button_color=('#FFFFFF', '#FF9800'), 
                  key='create_scholarship', bind_return_key=True),
         sg.Button('Cancel', size=(15,1), button_color=('#FFFFFF', '#9E9E9E'))],
        
        [sg.Text('', key='status', size=(80,2), text_color='#F44336', justification='center')]
    ]
    
    window = sg.Window(window_title, layout, 
                      size=(900, 750), finalize=True, modal=False)
    window.metadata = {'update_id': scholarship_id} if scholarship_id else {}
    return window


# ============================================================
# WINDOW: MY SCHOLARSHIPS (DONOR)
# ============================================================
def create_my_scholarships_window():
    global CURRENT_USER
    
    try:
        donor = fetch_one("SELECT id FROM donors WHERE donor_user_id = %s", (CURRENT_USER['id'],))
        
        if not donor:
            data = [["Please complete your profile first"]]
            headings = ["Message"]
            scholarships = []
        else:
            scholarships = fetch_all("""
                SELECT s.id, s.title, s.amount, s.deadline, s.is_active, s.created_at,
                       COUNT(a.id) as application_count
                FROM scholarships s
                LEFT JOIN applications a ON s.id = a.scholarship_id
                WHERE s.donor_id = %s
                GROUP BY s.id, s.title, s.amount, s.deadline, s.is_active, s.created_at
                ORDER BY s.created_at DESC
            """, (donor['id'],))
            
            if not scholarships:
                data = [["No scholarships created yet. Create your first scholarship!"]]
                headings = ["Message"]
            else:
                data = []
                for sch in scholarships:
                    deadline_str = sch['deadline'].strftime('%Y-%m-%d') if sch['deadline'] else 'No deadline'
                    status = 'ACTIVE' if sch['is_active'] else 'INACTIVE'
                    created = sch['created_at'].strftime('%Y-%m-%d') if sch['created_at'] else 'N/A'
                    
                    data.append([
                        str(sch['id']),
                        sch['title'][:35],
                        f"${float(sch['amount']):,.2f}",
                        deadline_str,
                        status,
                        str(sch['application_count']),
                        created
                    ])
                headings = ['ID', 'Title', 'Amount', 'Deadline', 'Status', 'Applications', 'Created']
    
    except Exception as e:
        print(f"Error loading scholarships: {e}")
        traceback.print_exc()
        data = [[f"Error: {e}"]]
        headings = ["Error"]
        scholarships = []
    
    layout = [
        [sg.Text('MY SCHOLARSHIPS', 
                font=('Arial', 20, 'bold'), 
                text_color='#FF9800',
                pad=(0, 15))],
        
        [sg.Text('Manage Your Scholarship Programs', 
                font=('Arial', 11), 
                text_color='#757575',
                pad=(0, 5))],
        
        [sg.Table(
            values=data,
            headings=headings,
            font=('Arial', 11),
            row_height=26,
            expand_x=True,
            expand_y=True,
            auto_size_columns=False,
            col_widths=[5, 28, 12, 12, 10, 12, 12],
            justification='left',
            num_rows=12,
            key='scholarships_table',
            enable_events=True,
            select_mode=sg.TABLE_SELECT_MODE_BROWSE,
            background_color='#FFFFFF',
            text_color='#000000',
            alternating_row_color='#F5F5F5',
            header_background_color='#FF9800',
            header_text_color='#FFFFFF'
        )],
        
        [sg.Text('', size=(1,1))],
        [sg.Button('Update Scholarship', size=(20,1), button_color=('#FFFFFF', '#2196F3'), key='update_scholarship'),
         sg.Button('← Back', size=(12,1), button_color=('#FFFFFF', '#9E9E9E'))]
    ]
    
    window = sg.Window('My Scholarships', layout, 
                      size=(950, 550), finalize=True, modal=False)
    
    # Store scholarships data in window metadata for easy access
    window.metadata = {'scholarships_data': scholarships}
    
    return window


def create_edit_scholarship_window(scholarship_id):
    """Create window to edit existing scholarship"""
    print(f"DEBUG: create_edit_scholarship_window called with ID: {scholarship_id}")
    
    try:
        # Fetch scholarship details
        scholarship = fetch_one("""
            SELECT * FROM scholarships WHERE id = %s
        """, (scholarship_id,))
        
        print(f"DEBUG: Scholarship fetched: {scholarship}")
        
        if not scholarship:
            sg.popup_error('Scholarship not found!', title='Error')
            return None
        
        # Safely extract values with proper error handling
        try:
            title = scholarship['title'] if 'title' in scholarship else ''
        except (KeyError, TypeError):
            title = ''
        
        try:
            amount = str(scholarship['amount']) if 'amount' in scholarship else ''
        except (KeyError, TypeError):
            amount = ''
        
        deadline = ''
        try:
            if 'deadline' in scholarship and scholarship['deadline']:
                deadline = scholarship['deadline'].strftime('%Y-%m-%d')
        except (KeyError, TypeError, AttributeError):
            deadline = ''
        
        try:
            description = scholarship['description'] if 'description' in scholarship else ''
        except (KeyError, TypeError):
            description = ''
        
        try:
            requirements = scholarship['requirements'] if 'requirements' in scholarship else ''
        except (KeyError, TypeError):
            requirements = ''
        
        try:
            is_active = scholarship['is_active'] if 'is_active' in scholarship else True
        except (KeyError, TypeError):
            is_active = True
        
        print(f"DEBUG: Values extracted - title: {title}, amount: {amount}, active: {is_active}")
        
        layout = [
            [sg.Text('EDIT SCHOLARSHIP', font=('Arial', 20, 'bold'), text_color='#FF9800')],
            [sg.Text('Update Scholarship Information', font=('Arial', 11), text_color='#757575')],
            [sg.HorizontalSeparator()],
            
            [sg.Frame('Basic Information', [
                [sg.Text('Title:', size=(15,1)), 
                 sg.Input(title, key='title', size=(50,1))],
                [sg.Text('Amount ($):', size=(15,1)), 
                 sg.Input(amount, key='amount', size=(20,1))],
                [sg.Text('Deadline:', size=(15,1)), 
                 sg.Input(deadline, key='deadline', size=(20,1)), 
                 sg.Text('(YYYY-MM-DD or leave blank)')],
            ])],
            
            [sg.Frame('Details', [
                [sg.Text('Description:', size=(15,1))],
                [sg.Multiline(description, key='description', size=(70,5))],
                [sg.Text('Requirements:', size=(15,1))],
                [sg.Multiline(requirements, key='requirements', size=(70,5))],
            ])],
            
            [sg.Frame('Status', [
                [sg.Checkbox('Active (Students can apply)', 
                            key='is_active', 
                            default=is_active,
                            text_color='#4CAF50')],
                [sg.Text('⚠️ Uncheck to make this scholarship inactive', 
                        font=('Arial', 9), 
                        text_color='#757575')]
            ])],
            
            [sg.Text('', size=(1,1))],
            [sg.Button('Save Changes', button_color=('#FFFFFF', '#4CAF50')),
             sg.Button('Cancel', button_color=('#FFFFFF', '#9E9E9E'))]
        ]
        
        window = sg.Window('Edit Scholarship', layout, size=(800, 650), finalize=True, modal=False)
        window.metadata = {'scholarship_id': scholarship_id}
        
        print(f"DEBUG: Window created successfully with metadata: {window.metadata}")
        return window
        
    except Exception as e:
        print(f"DEBUG ERROR in create_edit_scholarship_window: {e}")
        sg.popup_error(f'Error loading scholarship: {e}', title='Error')
        traceback.print_exc()
        return None

# ============================================================
# WINDOW: VIEW APPLICANTS (DONOR)
# ============================================================
def create_enhanced_view_applicants_window(scholarship_id=None):
    """
    Enhanced applicants view with award status
    Replaces: create_view_applicants_window()
    """
    global CURRENT_USER
    
    try:
        donor = fetch_one("SELECT id FROM donors WHERE donor_user_id = %s", 
                         (CURRENT_USER['id'],))
        
        if not donor:
            data = [["Please complete your profile first"]]
            headings = ["Message"]
            scholarship_title = "Unknown"
            applicants = []
        else:
            if scholarship_id:
                # View applicants for specific scholarship
                scholarship = fetch_one("SELECT title FROM scholarships WHERE id = %s", 
                                       (scholarship_id,))
                scholarship_title = scholarship['title'] if scholarship else "Unknown"
                
                applicants = fetch_all("""
                    SELECT a.id, a.student_id, a.scholarship_id, a.status, 
                           a.application_message, a.date_applied, a.date_reviewed,
                           s.first_name, s.last_name, s.email, s.phone, 
                           s.address, s.gpa, s.program,
                           aw.id as award_id, aw.payment_status
                    FROM applications a
                    JOIN students s ON a.student_id = s.id
                    LEFT JOIN awards aw ON a.id = aw.application_id
                    WHERE a.scholarship_id = %s
                    ORDER BY 
                        CASE a.status 
                            WHEN 'pending' THEN 1 
                            WHEN 'approved' THEN 2 
                            WHEN 'rejected' THEN 3 
                        END,
                        a.date_applied DESC
                """, (scholarship_id,))
            else:
                # View all applicants for all donor's scholarships
                scholarship_title = "All My Scholarships"
                
                applicants = fetch_all("""
                    SELECT a.id, a.student_id, a.scholarship_id, a.status,
                           a.application_message, a.date_applied, a.date_reviewed,
                           s.first_name, s.last_name, s.email, s.phone,
                           s.address, s.gpa, s.program,
                           sch.title as scholarship_title,
                           aw.id as award_id, aw.payment_status
                    FROM applications a
                    JOIN students s ON a.student_id = s.id
                    JOIN scholarships sch ON a.scholarship_id = sch.id
                    LEFT JOIN awards aw ON a.id = aw.application_id
                    WHERE sch.donor_id = %s
                    ORDER BY 
                        CASE a.status 
                            WHEN 'pending' THEN 1 
                            WHEN 'approved' THEN 2 
                            WHEN 'rejected' THEN 3 
                        END,
                        a.date_applied DESC
                """, (donor['id'],))
            
            if not applicants:
                data = [["No applications received yet"]]
                headings = ["Message"]
            else:
                data = []
                for app in applicants:
                    name = f"{app['first_name']} {app['last_name']}" if app['first_name'] else 'N/A'
                    gpa_str = f"{float(app['gpa']):.2f}" if app['gpa'] else 'N/A'
                    applied_date = app['date_applied'].strftime('%Y-%m-%d') if app['date_applied'] else 'N/A'
                    
                    # Status with emoji and award status
                    status = app['status'].upper() if app['status'] else 'PENDING'
                    if status == 'PENDING':
                        status_display = '🟡 PENDING'
                    elif status == 'APPROVED':
                        # Show payment status if award exists
                        if app['award_id']:
                            payment = app['payment_status'] or 'pending'
                            if payment == 'completed':
                                status_display = '🟢 PAID'
                            elif payment == 'processing':
                                status_display = '🟠 PROCESSING'
                            else:
                                status_display = '🟢 APPROVED'
                        else:
                            status_display = '🟢 APPROVED'
                    elif status == 'REJECTED':
                        status_display = '🔴 REJECTED'
                    else:
                        status_display = status
                    
                    # Message preview
                    message_preview = ''
                    if app['application_message']:
                        preview = app['application_message'][:40].strip()
                        message_preview = preview + '...' if len(app['application_message']) > 40 else preview
                    
                    if scholarship_id:
                        data.append([
                            str(app['id']),
                            name[:22],
                            app['program'][:18] if app['program'] else 'N/A',
                            gpa_str,
                            status_display,
                            applied_date,
                            message_preview[:35]
                        ])
                        headings = ['ID', 'Student Name', 'Program', 'GPA', 'Status', 'Applied', 'Message']
                    else:
                        data.append([
                            str(app['id']),
                            name[:18],
                            app['scholarship_title'][:20] if app.get('scholarship_title') else 'N/A',
                            gpa_str,
                            status_display,
                            applied_date
                        ])
                        headings = ['ID', 'Student', 'Scholarship', 'GPA', 'Status', 'Applied']
    
    except Exception as e:
        print(f"Error loading applicants: {e}")
        traceback.print_exc()
        data = [[f"Error: {e}"]]
        headings = ["Error"]
        scholarship_title = "Error"
        applicants = []
    
    col_widths = [5, 20, 16, 8, 16, 12, 30] if scholarship_id else [5, 17, 18, 8, 15, 12]
    
    pending_count = sum(1 for app in applicants if app.get('status') == 'pending')
    approved_count = sum(1 for app in applicants if app.get('status') == 'approved')
    
    layout = [
        [sg.Text('VIEW APPLICANTS', 
                font=('Arial', 20, 'bold'), 
                text_color='#2196F3',
                pad=(0, 15))],
        
        [sg.Text(f'Scholarship: {scholarship_title}', 
                font=('Arial', 12, 'bold'), 
                text_color='#333333')],
        
        [sg.Text(f'Total: {len(applicants)} | Pending: {pending_count} | Approved: {approved_count}', 
                font=('Arial', 10), 
                text_color='#757575',
                pad=(0, 10))],
        
        [sg.HorizontalSeparator()],
        
        [sg.Table(
            values=data,
            headings=headings,
            font=('Arial', 10),
            row_height=28,
            expand_x=True,
            expand_y=True,
            auto_size_columns=False,
            col_widths=col_widths,
            justification='left',
            num_rows=13,
            key='applicants_table',
            enable_events=True,
            select_mode=sg.TABLE_SELECT_MODE_BROWSE,
            background_color='#FFFFFF',
            alternating_row_color='#F5F5F5',
            header_background_color='#2196F3',
            header_text_color='#FFFFFF'
        )],
        
        [sg.Text('', size=(1,1))],
        [sg.Text('💡 Tip: Approved applications automatically create award records for payment tracking', 
                font=('Arial', 9, 'italic'), text_color='#757575')],
        
        [sg.Button('View Details', size=(14,1), button_color=('#FFFFFF', '#2196F3')),
         sg.Button('Approve', size=(12,1), button_color=('#FFFFFF', '#4CAF50')),
         sg.Button('Reject', size=(12,1), button_color=('#FFFFFF', '#F44336')),
         sg.Button('View Award', size=(12,1), button_color=('#FFFFFF', '#9C27B0')),
         sg.Button('← Back', size=(12,1), button_color=('#FFFFFF', '#9E9E9E'))]
    ]
    
    window = sg.Window('View Applicants', layout, 
                      size=(1100, 650), finalize=True, modal=False)
    
    if not hasattr(window, 'metadata') or window.metadata is None:
        window.metadata = {}
    
    window.metadata['scholarship_id'] = scholarship_id
    window.metadata['applicants_data'] = applicants
    
    return window

# WINDOW :AWARD RECORD FOR APPROVED APPLICATIONS
def create_award_record_for_approved_application(application_id):
    """
    Create award record when application is approved
    This should be called automatically after approval
    """
    try:
        # Get application details
        app = fetch_one("""
            SELECT a.*, s.amount, s.title as scholarship_title,
                   st.first_name, st.last_name
            FROM applications a
            JOIN scholarships s ON a.scholarship_id = s.id
            JOIN students st ON a.student_id = st.id
            WHERE a.id = %s
        """, (application_id,))
        
        if not app:
            return False, "Application not found"
        
        if app['status'] != 'approved':
            return False, "Application not approved"
        
        # Check if award already exists
        existing = fetch_one("SELECT id FROM awards WHERE application_id = %s", 
                           (application_id,))
        if existing:
            return True, f"Award already exists (Award ID: {existing['id']})"
        
        # Create award record
        conn = get_conn()
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        INSERT INTO awards 
                        (application_id, amount, award_date, payment_status, notes)
                        VALUES (%s, %s, %s, %s, %s)
                        RETURNING id
                    """, (
                        application_id, 
                        app['amount'], 
                        datetime.now().date(), 
                        'pending',
                        f"Award created for {app['first_name']} {app['last_name']} - {app['scholarship_title']}"
                    ))
                    result = cur.fetchone()
                    award_id = result[0] if result else None
            
            conn.close()
            
            if award_id:
                return True, f"Award created successfully (Award ID: {award_id})"
            else:
                return False, "Failed to create award"
                
        except Exception as e:
            conn.close()
            return False, f"Database error: {e}"
        
    except Exception as e:
        print(f"Error creating award: {e}")
        traceback.print_exc()
        return False, f"Error: {e}"
# ============================================================
# WINDOW: STUDENT PROFILE (CARD-BASED)
# ============================================================
def create_student_profile_window():
    global CURRENT_USER
    try:
        student = fetch_one("SELECT * FROM students WHERE student_user_id = %s", (CURRENT_USER['id'],))
    except:
        student = None

    first = student['first_name'] if student and student.get('first_name') else ''
    last = student['last_name'] if student and student.get('last_name') else ''
    email = student['email'] if student and student.get('email') else ''
    phone = student['phone'] if student and student.get('phone') else ''
    address = student['address'] if student and student.get('address') else ''
    major = student['major'] if student and student.get('major') else ''  # ✅ FIXED: Changed to 'major'
    gpa = student['gpa'] if student and student.get('gpa') else ''
    
    # Parse Date of Birth
    dob_day = ''
    dob_month = ''
    dob_year = ''
    if student and student.get('date_of_birth'):
        try:
            dob = student['date_of_birth']
            dob_day = str(dob.day)
            dob_month = dob.strftime('%B')
            dob_year = str(dob.year)
        except:
            pass
    
    # Dropdown options
    days = [''] + [str(i) for i in range(1, 32)]
    months = ['', 'January', 'February', 'March', 'April', 'May', 'June', 
              'July', 'August', 'September', 'October', 'November', 'December']
    years = [''] + [str(i) for i in range(1950, 2026)]
    
    # Major options (matching scholarship criteria)
    majors = [
        '', 
        'Computer Science', 
        'Engineering', 
        'Business Administration',
        'Nursing', 
        'Education', 
        'Biology', 
        'Mathematics', 
        'Psychology',
        'Communications', 
        'Arts',
        'Physics',
        'Chemistry',
        'Economics',
        'Political Science',
        'History',
        'English Literature',
        'Medicine',
        'Law',
        'Architecture',
        'Other'
    ]
    
    layout = [
        [sg.Text('MY PROFILE', font=('Arial', 20, 'bold'), text_color='#4CAF50', pad=(0, 15))],
        
        [sg.Frame('Personal Information', [
            [sg.Text('First name:', size=(12,1)), 
             sg.Input(first, key='first_name', size=(30,1), disabled=True, 
                     text_color='#212121', 
                     disabled_readonly_text_color='#212121',
                     background_color='#F5F5F5',
                     disabled_readonly_background_color='#F5F5F5')],
            
            [sg.Text('Last name:', size=(12,1)), 
             sg.Input(last, key='last_name', size=(30,1), disabled=True,
                     text_color='#212121',
                     disabled_readonly_text_color='#212121',
                     background_color='#F5F5F5',
                     disabled_readonly_background_color='#F5F5F5')],
            
            [sg.Text('Date of Birth:', size=(12,1)),
             sg.Combo(months, default_value=dob_month, key='dob_month', size=(12,1),
                     disabled=True, readonly=True, 
                     background_color='#F5F5F5', 
                     text_color='#212121'),
             sg.Combo(days, default_value=dob_day, key='dob_day', size=(5,1),
                     disabled=True, readonly=True, 
                     background_color='#F5F5F5', 
                     text_color='#212121'),
             sg.Combo(years, default_value=dob_year, key='dob_year', size=(8,1),
                     disabled=True, readonly=True, 
                     background_color='#F5F5F5', 
                     text_color='#212121')],
            
            [sg.Text('Email:', size=(12,1)), 
             sg.Input(email, key='email', size=(30,1), disabled=True,
                     text_color='#212121',
                     disabled_readonly_text_color='#212121',
                     background_color='#F5F5F5',
                     disabled_readonly_background_color='#F5F5F5')],
            
            [sg.Text('Phone:', size=(12,1)), 
             sg.Input(phone, key='phone', size=(30,1), disabled=True,
                     text_color='#212121',
                     disabled_readonly_text_color='#212121',
                     background_color='#F5F5F5',
                     disabled_readonly_background_color='#F5F5F5')],
            
            [sg.Text('Address:', size=(12,1)), 
             sg.Input(address, key='address', size=(30,1), disabled=True,
                     text_color='#212121',
                     disabled_readonly_text_color='#212121',
                     background_color='#F5F5F5',
                     disabled_readonly_background_color='#F5F5F5')],
        ], pad=(15, 10))],
        
        [sg.Frame('Academic Information', [
            [sg.Text('Major:', size=(12,1)), 
             sg.Combo(majors, default_value=major, key='major', size=(30,1),
                     disabled=True, readonly=True, 
                     background_color='#F5F5F5', 
                     text_color='#212121')],
            
            [sg.Text('GPA:', size=(12,1)), 
             sg.Input(str(gpa), key='gpa', size=(10,1), disabled=True,
                     text_color='#212121',
                     disabled_readonly_text_color='#212121',
                     background_color='#F5F5F5',
                     disabled_readonly_background_color='#F5F5F5')],
        ], pad=(15, 10))],
        
        [sg.Text('', size=(1,1))],
        
        [sg.Button('Edit Profile', key='edit_profile', button_color=('#FFFFFF', '#4CAF50'), size=(15,1)),
         sg.Button('Save Changes', key='save_profile_student', button_color=('#FFFFFF', '#2196F3'), size=(15,1), disabled=True),
         sg.Button('Account Settings', key='account_settings', button_color=('#FFFFFF', '#9C27B0'), size=(15,1)),
         sg.Button('Cancel', key='cancel_profile', button_color=('#FFFFFF', '#9E9E9E'), size=(12,1))],
    ]

    return sg.Window('My Profile - Student', layout, size=(600, 560), finalize=True, modal=False)



def create_donor_profile_window():
    global CURRENT_USER
    try:
        donor = fetch_one("SELECT * FROM donors WHERE donor_user_id = %s", (CURRENT_USER['id'],))
    except:
        donor = None

    name = donor['name'] if donor and donor.get('name') else ''
    donor_type = donor['donor_type'] if donor and donor.get('donor_type') else ''
    email = donor['contact_email'] if donor and donor.get('contact_email') else ''
    phone = donor['contact_phone'] if donor and donor.get('contact_phone') else ''
    address = donor['address'] if donor and donor.get('address') else ''

    layout = [
        [sg.Text('MY PROFILE', font=('Arial', 20, 'bold'), text_color='#FF9800')],
        [sg.Frame('Donor Information', [
            [sg.Text('Name / Organization:', size=(18,1)), 
             sg.Input(name, key='donor_name', size=(36,1), disabled=True,
                      text_color='#000000', disabled_readonly_background_color='#F0F0F0')],
            [sg.Text('Donor Type:', size=(18,1)), 
             sg.Input(donor_type, key='donor_type', size=(20,1), disabled=True,
                      text_color='#000000', disabled_readonly_background_color='#F0F0F0')],
            [sg.Text('Contact Email:', size=(18,1)), 
             sg.Input(email, key='donor_email', size=(36,1), disabled=True,
                      text_color='#000000', disabled_readonly_background_color='#F0F0F0')],
            [sg.Text('Contact Phone:', size=(18,1)), 
             sg.Input(phone, key='contact_phone', size=(20,1), disabled=True,
                      text_color='#000000', disabled_readonly_background_color='#F0F0F0')],
            [sg.Text('Address:', size=(18,1)), 
             sg.Input(address, key='donor_address', size=(50,1), disabled=True,
                      text_color='#000000', disabled_readonly_background_color='#F0F0F0')],
        ])],
        [sg.Text('', size=(1,1))],
        [sg.Button('Edit Profile', key='edit_profile', button_color=('#FFFFFF', '#FF9800')),
         sg.Button('Save Changes', key='save_profile_donor', button_color=('#FFFFFF', '#2196F3'), disabled=True),
         sg.Button('Account Settings', key='account_settings', button_color=('#FFFFFF', '#9C27B0')),
         sg.Button('Cancel', key='cancel_profile', button_color=('#FFFFFF', '#9E9E9E'))]
    ]

    return sg.Window('My Profile - Donor', layout, size=(720, 520), finalize=True, modal=False)
def create_view_awards_window():
    """
    NEW WINDOW: View all awards for donor's scholarships
    """
    global CURRENT_USER
    
    try:
        donor = fetch_one("SELECT id FROM donors WHERE donor_user_id = %s", 
                         (CURRENT_USER['id'],))
        
        if not donor:
            data = [["Please complete your profile first"]]
            headings = ["Message"]
            awards = []
        else:
            # Get all awards for this donor's scholarships
            awards = fetch_all("""
                SELECT aw.id, aw.application_id, aw.amount, aw.award_date,
                       aw.payment_status, aw.payment_method, aw.payment_reference,
                       aw.disbursement_date, aw.notes,
                       s.first_name, s.last_name, s.email, s.phone,
                       sch.title as scholarship_title
                FROM awards aw
                JOIN applications a ON aw.application_id = a.id
                JOIN students s ON a.student_id = s.id
                JOIN scholarships sch ON a.scholarship_id = sch.id
                WHERE sch.donor_id = %s
                ORDER BY aw.award_date DESC
            """, (donor['id'],))
            
            if not awards:
                data = [["No awards created yet. Awards are created when you approve applications."]]
                headings = ["Message"]
            else:
                data = []
                for aw in awards:
                    student_name = f"{aw['first_name']} {aw['last_name']}"
                    award_date = aw['award_date'].strftime('%Y-%m-%d') if aw['award_date'] else 'N/A'
                    
                    # Payment status with icons
                    status = aw['payment_status'] or 'pending'
                    status_icons = {
                        'pending': '🟡 PENDING',
                        'processing': '🟠 PROCESSING',
                        'completed': '🟢 COMPLETED',
                        'failed': '🔴 FAILED',
                        'cancelled': '⚫ CANCELLED'
                    }
                    status_display = status_icons.get(status, status.upper())
                    
                    disbursed = aw['disbursement_date'].strftime('%Y-%m-%d') if aw['disbursement_date'] else 'Not yet'
                    
                    data.append([
                        str(aw['id']),
                        student_name[:25],
                        aw['scholarship_title'][:30],
                        f"${float(aw['amount']):,.2f}",
                        award_date,
                        status_display,
                        disbursed
                    ])
                
                headings = ['ID', 'Student', 'Scholarship', 'Amount', 'Awarded', 'Status', 'Disbursed']
        
        # Count by status
        pending = sum(1 for aw in awards if aw.get('payment_status') == 'pending')
        completed = sum(1 for aw in awards if aw.get('payment_status') == 'completed')
        total_amount = sum(float(aw['amount']) for aw in awards)
        
    except Exception as e:
        print(f"Error loading awards: {e}")
        traceback.print_exc()
        data = [[f"Error: {e}"]]
        headings = ["Error"]
        awards = []
        pending = completed = 0
        total_amount = 0
    
    layout = [
        [sg.Text('AWARDS & PAYMENTS', 
                font=('Arial', 20, 'bold'), 
                text_color='#9C27B0',
                pad=(0, 15))],
        
        [sg.Text(f'Total Awards: {len(awards)} | Pending: {pending} | Completed: {completed} | Total Amount: ${total_amount:,.2f}', 
                font=('Arial', 10), 
                text_color='#757575',
                pad=(0, 10))],
        
        [sg.HorizontalSeparator()],
        
        [sg.Table(
            values=data,
            headings=headings,
            font=('Arial', 10),
            row_height=28,
            expand_x=True,
            expand_y=True,
            auto_size_columns=False,
            col_widths=[5, 22, 25, 12, 12, 15, 12],
            justification='left',
            num_rows=12,
            key='awards_table',
            enable_events=True,
            select_mode=sg.TABLE_SELECT_MODE_BROWSE,
            background_color='#FFFFFF',
            alternating_row_color='#F5F5F5',
            header_background_color='#9C27B0',
            header_text_color='#FFFFFF'
        )],
        
        [sg.Text('', size=(1,1))],
        [sg.Text('💡 Awards are automatically created when you approve applications', 
                font=('Arial', 9, 'italic'), text_color='#757575')],
        
        [sg.Button('View Details', size=(14,1), button_color=('#FFFFFF', '#2196F3')),
         sg.Button('Mark as Paid', size=(14,1), button_color=('#FFFFFF', '#4CAF50')),
         sg.Button('Refresh', size=(12,1), button_color=('#FFFFFF', '#FF9800')),
         sg.Button('← Back', size=(12,1), button_color=('#FFFFFF', '#9E9E9E'))]
    ]
    
    window = sg.Window('View Awards', layout, 
                      size=(1100, 650), finalize=True, modal=False)
    
    window.metadata = {'awards_data': awards}
    return window

def show_award_details(award_id, awards_data):
    """Show detailed award information in a popup"""
    try:
        # Find award in data
        award = None
        for aw in awards_data:
            if aw['id'] == award_id:
                award = aw
                break
        
        if not award:
            sg.popup_error('Award not found!', title='Error')
            return
        
        student_name = f"{award['first_name']} {award['last_name']}"
        
        # Format dates
        award_date = award['award_date'].strftime('%B %d, %Y') if award['award_date'] else 'N/A'
        disbursed = award['disbursement_date'].strftime('%B %d, %Y') if award['disbursement_date'] else 'Not disbursed yet'
        
        # Payment status
        status_map = {
            'pending': '🟡 Pending Payment',
            'processing': '🟠 Payment Processing',
            'completed': '🟢 Payment Completed',
            'failed': '🔴 Payment Failed',
            'cancelled': '⚫ Award Cancelled'
        }
        status = award['payment_status'] or 'pending'
        status_text = status_map.get(status, status.upper())
        
        message = f"""
╔══════════════════════════════════════════════════════════╗
║                    AWARD DETAILS                          ║
╚══════════════════════════════════════════════════════════╝

💰 AWARD INFORMATION
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Award ID:           {award['id']}
Amount:             ${float(award['amount']):,.2f}
Award Date:         {award_date}
Status:             {status_text}

👤 RECIPIENT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Student:            {student_name}
Email:              {award['email']}
Phone:              {award['phone']}
Scholarship:        {award['scholarship_title']}

💳 PAYMENT DETAILS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Payment Method:     {award['payment_method'] or 'Not specified'}
Reference Number:   {award['payment_reference'] or 'N/A'}
Disbursement Date:  {disbursed}

📝 NOTES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{award['notes'] or 'No additional notes'}
"""
        
        sg.popup_scrolled(message, 
                         title=f'Award Details - {student_name}',
                         size=(70, 30),
                         font=('Courier', 10))
        
    except Exception as e:
        sg.popup_error(f'Error showing award details: {e}', title='Error')
        traceback.print_exc()



# ============================================================
# WINDOW: ACCOUNT SETTINGS
# ============================================================
def create_account_settings_window():
    layout = [
        [sg.Text('ACCOUNT SETTINGS', font=('Arial', 18, 'bold'))],
        [sg.Frame('Change Username', [
            [sg.Text('New Username:', size=(15,1)), sg.Input('', key='new_username', size=(30,1))],
        ])],
        [sg.Frame('Change Password', [
            [sg.Text('Current Password:', size=(15,1)), sg.Input('', key='current_password', size=(30,1), password_char='●')],
            [sg.Text('New Password:', size=(15,1)), sg.Input('', key='new_password', size=(30,1), password_char='●')],
            [sg.Text('Confirm Password:', size=(15,1)), sg.Input('', key='confirm_password', size=(30,1), password_char='●')],
        ])],
        [sg.Text('', size=(1,1))],
        [sg.Button('Save', key='save_account_settings', button_color=('#FFFFFF', '#4CAF50')),
         sg.Button('Back', key='back_from_account_settings', button_color=('#FFFFFF', '#9E9E9E'))]
    ]
    return sg.Window('Account Settings', layout, size=(600, 380), finalize=True, modal=False)

# ============================================================
# MAIN FUNCTION - THE ENGINE OF THE ENTIRE SYSTEM
# ============================================================
def main():
    global CURRENT_USER, CURRENT_ROLE

    # Test database connection first
    try:
        print("Testing database connection...")
        conn = get_conn()
        conn.close()
        print("✓ Database connection successful")
    except Exception as e:
        sg.popup_error(f"Database Connection Error!\n\n{e}\n\nPlease check your database configuration.", title="Connection Error")
        return

    # Ensure at least one admin account exists
    try:
        ensure_default_admin()
    except Exception as e:
        print(f"Warning: Could not create default admin: {e}")
    
    # Start with role selection
    window = create_role_selection_window()
    window_type = 'role_selection'
    
    while True:
        try:
            event, values = window.read()
            
            if event == sg.WINDOW_CLOSED:
                break
            
            # ============================================================
            # ROLE SELECTION SCREEN
            # ============================================================
            if window_type == 'role_selection':
                if event == 'student_role':
                    print("Opening student login...")
                    window.close()
                    window = create_student_login_window()
                    window_type = 'student_login'
                
                elif event == 'donor_role':
                    print("Opening donor login...")
                    window.close()
                    window = create_donor_login_window()
                    window_type = 'donor_login'
                
                elif event == 'admin_role':
                    print("Opening admin login...")
                    window.close()
                    window = create_admin_login_window()
                    window_type = 'admin_login'
                elif event == 'exit_app':
                    if sg.popup_yes_no('Exit the application?', title='Confirm Exit') == 'Yes':
                        window.close()
                        break
            # ============================================================
            # STUDENT LOGIN
            # ============================================================
            elif window_type == 'student_login':
                if event == '← Back':
                    window.close()
                    window = create_role_selection_window()
                    window_type = 'role_selection'
                
                elif event == 'Register':
                    window.close()
                    window = create_student_registration_window()
                    window_type = 'student_registration'
                
                elif event == 'Login':
                    username = values['username'].strip()
                    password = values['password']
                    
                    if not username or not password:
                        window['status'].update('Please enter username and password')
                        continue
                    
                    print(f"Attempting student login for: {username}")
                    user = authenticate_student(username, password)
                    if user:
                        print(f"Login successful: {user}")
                        CURRENT_USER = user
                        CURRENT_ROLE = 'student'
                        window.close()
                        
                        # For now, go directly to home (skip profile completion check)
                        window = create_student_home_window()
                        window_type = 'student_home'
                    else:
                        window['status'].update('Invalid username or password')
            
            # ============================================================
            # STUDENT REGISTRATION
            # ============================================================
            elif window_type == 'student_registration':
                if event in (sg.WINDOW_CLOSED, 'Cancel'):
                    window.close()
                    window = create_student_login_window()
                    window_type = 'student_login'
                
                elif event == 'register':
                    username = values['username'].strip()
                    password = values['password']
                    confirm = values['confirm']
                    
                    # Validation
                    if not username or not password:
                        window['status'].update('❌ Please fill in all required fields')
                        continue
                    
                    if len(username) < 3:
                        window['status'].update('❌ Username must be at least 3 characters')
                        continue
                    
                    if len(password) < 6:
                        window['status'].update('❌ Password must be at least 6 characters')
                        continue
                    
                    if password != confirm:
                        window['status'].update('❌ Passwords do not match')
                        continue
                    
                    # Attempt registration
                    print(f"Attempting student registration for: {username}")
                    success, message = register_student(username, password)
                    
                    if success:
                        sg.popup_ok(
                            '✅ Registration Successful!\n\n'
                            'Your student account has been created.\n'
                            'Please login with your credentials.',
                            title='Success',
                            button_color=('#FFFFFF', '#4CAF50')
                        )
                        window.close()
                        window = create_student_login_window()
                        window_type = 'student_login'
                    else:
                        window['status'].update(f'❌ {message}')
            
            # ============================================================
            # DONOR LOGIN
            # ============================================================
            elif window_type == 'donor_login':
                if event == '← Back':
                    window.close()
                    window = create_role_selection_window()
                    window_type = 'role_selection'
                
                elif event == 'Register':
                    window.close()
                    window = create_donor_registration_window()
                    window_type = 'donor_registration'
                
                elif event == 'Login':
                    username = values['username'].strip()
                    password = values['password']
                    
                    if not username or not password:
                        window['status'].update('Please enter username and password')
                        continue
                    
                    print(f"Attempting donor login for: {username}")
                    user = authenticate_donor(username, password)
                    if user:
                        print(f"Login successful: {user}")
                        CURRENT_USER = user
                        CURRENT_ROLE = 'donor'
                        window.close()
                        
                        window = create_donor_home_window()
                        window_type = 'donor_home'
                    else:
                        window['status'].update('Invalid username or password')
            
            # ============================================================
            # DONOR REGISTRATION
            # ============================================================
            elif window_type == 'donor_registration':
                if event in (sg.WINDOW_CLOSED, 'Cancel'):
                    window.close()
                    window = create_donor_login_window()
                    window_type = 'donor_login'
                
                elif event == 'register':
                    username = values['username'].strip()
                    password = values['password']
                    confirm = values['confirm']
                    
                    # Validation
                    if not username or not password:
                        window['status'].update('❌ Please fill in all required fields')
                        continue
                    
                    if len(username) < 3:
                        window['status'].update('❌ Username must be at least 3 characters')
                        continue
                    
                    if len(password) < 6:
                        window['status'].update('❌ Password must be at least 6 characters')
                        continue
                    
                    if password != confirm:
                        window['status'].update('❌ Passwords do not match')
                        continue
                    
                    # Attempt registration
                    print(f"Attempting donor registration for: {username}")
                    success, message = register_donor(username, password)
                    
                    if success:
                        sg.popup_ok(
                            '✅ Registration Successful!\n\n'
                            'Your donor account has been created.\n'
                            'Please login with your credentials.',
                            title='Success',
                            button_color=('#FFFFFF', '#FF9800')
                        )
                        window.close()
                        window = create_donor_login_window()
                        window_type = 'donor_login'
                    else:
                        window['status'].update(f'❌ {message}')
            
            # ============================================================
            # ADMIN LOGIN
            # ============================================================
            elif window_type == 'admin_login':
                if event == '← Back':
                    window.close()
                    window = create_role_selection_window()
                    window_type = 'role_selection'
                
                elif event == 'Login':
                    username = values['username'].strip()
                    password = values['password']
                    
                    if not username or not password:
                        window['status'].update('Please enter username and password')
                        continue
                    
                    print(f"Attempting admin login for: {username}")
                    user = authenticate_admin(username, password)
                    if user:
                        print(f"Login successful: {user}")
                        CURRENT_USER = user
                        CURRENT_ROLE = 'admin'
                        window.close()
                        window = create_admin_home_window()
                        window_type = 'admin_home'
                    else:
                        window['status'].update('Invalid admin credentials')
            
            # ============================================================
            # STUDENT HOME
            # ============================================================
            elif window_type == 'student_home':
                if event == 'browse_scholarships':
                    window.close()
                    window = create_enhanced_browse_scholarships_window()
                    window_type = 'browse_scholarships'
                
                elif event == 'my_applications':
                    window.close()
                    window = create_my_applications_window()
                    window_type = 'my_applications'
                
                elif event == 'my_profile':
                    window.close()
                    window = create_student_profile_window()
                    window_type = 'student_profile'
                
                elif event == 'Logout':
                    if sg.popup_yes_no('Logout?', title='Confirm') == 'Yes':
                        CURRENT_USER = None
                        CURRENT_ROLE = None
                        window.close()
                        window = create_role_selection_window()
                        window_type = 'role_selection'
                
                elif event == 'Exit Program':
                    if sg.popup_yes_no('Exit the application?', title='Confirm Exit') == 'Yes':
                        window.close()
                        break
                
                else:
                    sg.popup_ok(f'Feature "{event}" coming soon!', title='Coming Soon')
            
            # ============================================================
            # DONOR HOME
            # ============================================================
            elif window_type == 'donor_home':
                if event == 'create_scholarship':
                    window.close()
                    window = create_enhanced_scholarship_window()
                    window_type = 'create_scholarship'
                
                elif event == 'my_scholarships':
                    window.close()
                    window = create_my_scholarships_window()
                    window_type = 'my_scholarships'
                
                elif event == 'view_applicants':
                    window.close()
                    window = create_enhanced_view_applicants_window()
                    window_type = 'view_applicants'
                elif event == 'view_awards':
                    window.close()
                    window = create_view_awards_window()
                    window_type = 'view_awards'

                elif event == 'my_profile':
                    window.close()
                    window = create_donor_profile_window()
                    window_type = 'donor_profile'
                
                elif event == 'Logout':
                    if sg.popup_yes_no('Logout?', title='Confirm') == 'Yes':
                        CURRENT_USER = None
                        CURRENT_ROLE = None
                        window.close()
                        window = create_role_selection_window()
                        window_type = 'role_selection'
                
                elif event == 'Exit Program':
                    if sg.popup_yes_no('Exit the application?', title='Confirm Exit') == 'Yes':
                        window.close()
                        break
                
                else:
                    sg.popup_ok(f'Feature "{event}" coming soon!', title='Coming Soon')
            
            # ============================================================
            # STUDENT PROFILE
            # ============================================================
            elif window_type == 'student_profile':
                if event in (sg.WINDOW_CLOSED, 'cancel_profile'):
                    window.close()
                    window = create_student_home_window()
                    window_type = 'student_home'

                elif event == 'edit_profile':
                    # enable inputs for editing
                    for key in ('first_name','last_name','email','phone','address','major','gpa'):
                        try:
                            window[key].update(disabled=False)
                        except Exception:
                            pass
                    for key in ('dob_month', 'dob_day', 'dob_year','major'):
                        try:
                            window[key].update(disabled=False)
                        except Exception:
                            pass
                    window['edit_profile'].update(disabled=True)
                    window['save_profile_student'].update(disabled=False)

                elif event == 'account_settings':
                    window.close()
                    window = create_account_settings_window()
                    window_type = 'account_settings'

                elif event == 'save_profile_student':
                    try:
                        # Collect values from the form
                        first = values.get('first_name','').strip()
                        last = values.get('last_name','').strip()
                        email = values.get('email','').strip()
                        phone = values.get('phone','').strip()
                        address = values.get('address','').strip()
                        major = values.get('major','').strip()
                        gpa = values.get('gpa','').strip() or None
                        dob_month = values.get('dob_month','').strip()
                        dob_day = values.get('dob_day','').strip()
                        dob_year = values.get('dob_year','').strip()
                        
                        if not major:
                            sg.popup_error('Please select your major!', title='Validation Error')
                            continue
        
                        date_of_birth = None
                        if dob_month and dob_day and dob_year:
                            try:
                                month_names = ['January', 'February', 'March', 'April', 'May', 'June',
                                            'July', 'August', 'September', 'October', 'November', 'December']
                                month_num = month_names.index(dob_month) + 1
                                date_of_birth = datetime(int(dob_year), month_num, int(dob_day)).date()
                            except (ValueError, IndexError):
                                sg.popup_error('Invalid date of birth. Please check your selection.', title='Error')
                                continue
        
                        existing_student = fetch_one("SELECT id FROM students WHERE student_user_id = %s", (CURRENT_USER['id'],))
        
                        if existing_student:
                            # ✅ CHANGED: program → major in UPDATE query
                            execute("""
                                UPDATE students SET first_name=%s, last_name=%s, email=%s,
                                phone=%s, address=%s, major=%s, gpa=%s, date_of_birth=%s, profile_completed=TRUE
                                WHERE student_user_id = %s
                            """, (first, last, email, phone, address, major, gpa, date_of_birth, CURRENT_USER['id']))
                        else:
                            new_code = f"STUD-{int(datetime.now().timestamp()) % 100000:05d}"
                            # ✅ CHANGED: program → major in INSERT query
                            execute("""
                                INSERT INTO students (student_user_id, student_code, first_name, last_name, email, phone, address, major, gpa, date_of_birth, profile_completed)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
                            """, (CURRENT_USER['id'], new_code, first, last, email, phone, address, major, gpa, date_of_birth))

                        sg.popup_ok('✅ Profile updated successfully!', title='Success')

                        # Re-enable combo box as disabled
                        for key in ('first_name','last_name','email','phone','address','gpa'):
                            try:
                                window[key].update(disabled=True)
                            except Exception:
                                pass
                        for key in ('dob_month', 'dob_day', 'dob_year', 'major'):  # ✅ ADDED 'major'
                            try:
                                window[key].update(disabled=True)
                            except Exception:
                                pass
        
                        window['edit_profile'].update(disabled=False)
                        window['save_profile_student'].update(disabled=True)

                        # Refresh window
                        window.close()
                        window = create_student_profile_window()
                        window_type = 'student_profile'

                    except Exception as e:
                        sg.popup_error(f'Error saving profile: {e}', title='Error')
                        traceback.print_exc()

            # ============================================================
            # DONOR PROFILE
            # ============================================================
            elif window_type == 'donor_profile':
                if event in (sg.WINDOW_CLOSED, 'cancel_profile'):
                    window.close()
                    window = create_donor_home_window()
                    window_type = 'donor_home'

                elif event == 'edit_profile':
                    for key in ('donor_name','donor_type','donor_email','contact_phone','donor_address'):
                        try:
                            window[key].update(disabled=False)
                        except Exception:
                            pass
                    window['edit_profile'].update(disabled=True)
                    window['save_profile_donor'].update(disabled=False)

                elif event == 'account_settings':
                    window.close()
                    window = create_account_settings_window()
                    window_type = 'account_settings'

                elif event == 'save_profile_donor':
                    try:
                        name = values.get('donor_name','').strip()
                        donor_type = values.get('donor_type','').strip()
                        email = values.get('donor_email','').strip()
                        phone = values.get('contact_phone','').strip()
                        address = values.get('donor_address','').strip()

                        existing_donor = fetch_one("SELECT id FROM donors WHERE donor_user_id = %s", (CURRENT_USER['id'],))
                        if existing_donor:
                            execute("""
                                UPDATE donors SET name=%s, donor_type=%s, contact_email=%s, contact_phone=%s, address=%s, profile_completed=TRUE
                                WHERE donor_user_id = %s
                            """, (name, donor_type, email, phone, address, CURRENT_USER['id']))
                        else:
                            new_code = f"DONOR-{int(datetime.now().timestamp()) % 100000:05d}"
                            execute("""
                                INSERT INTO donors (donor_user_id, donor_code, name, donor_type, contact_email, contact_phone, address, profile_completed)
                                VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)
                            """, (CURRENT_USER['id'], new_code, name, donor_type, email, phone, address))

                        sg.popup_ok('Profile updated successfully', title='Success')

                        for key in ('donor_name','donor_type','donor_email','contact_phone','donor_address'):
                            try:
                                window[key].update(disabled=True)
                            except Exception:
                                pass
                        window['edit_profile'].update(disabled=False)
                        window['save_profile_donor'].update(disabled=True)

                        # Refresh donor profile window
                        window.close()
                        window = create_donor_profile_window()
                        window_type = 'donor_profile'

                    except Exception as e:
                        sg.popup_error(f'Error saving donor profile: {e}', title='Error')
                        traceback.print_exc()

            # ============================================================
            # ACCOUNT SETTINGS WINDOW
            # ============================================================
            elif window_type == 'account_settings':
                if event in (sg.WINDOW_CLOSED, 'back_from_account_settings'):
                    window.close()
                    # Return to the appropriate profile window based on user role
                    if CURRENT_ROLE == 'student':
                        window = create_student_profile_window()
                        window_type = 'student_profile'

                    elif CURRENT_ROLE == 'donor':
                        window = create_donor_profile_window()
                        window_type = 'donor_profile'

                    elif CURRENT_ROLE == 'admin':
                        window = create_admin_home_window()
                        window_type = 'admin_home'

                    else:
                        # fallback
                        window = create_role_selection_window()
                        window_type = 'role_selection'  
    
                elif event == 'save_account_settings':
                    new_username = values['new_username'].strip()
                    current_password = values['current_password'].strip()
                    new_password = values['new_password'].strip()
                    confirm_password = values['confirm_password'].strip()

                    # Validate inputs
                    if not new_username and not current_password:
                        sg.popup_ok('Please enter either a new username or password to change.', title='No Changes')
                        continue
        
                    try:
                        # Determine which table to update based on role
                        if CURRENT_ROLE == 'student':
                            user_table = 'student_users'
                            
                        elif CURRENT_ROLE == 'donor':
                            user_table = 'donor_users'
                            
                        elif CURRENT_ROLE == 'admin':
                            user_table = 'system_users'
                        
                        else:
                            sg.popup_error('Unknown user role. Cannot update account.', title='Error')
                            continue
                        
                        # Change username if provided
                        if new_username:
                            if len(new_username) < 3:
                                sg.popup_error('Username must be at least 3 characters!', title='Error')
                                continue
                            
                            # Check if username already exists (FIXED: removed extra parenthesis)
                            existing = fetch_one(f"SELECT id FROM {user_table} WHERE username = %s AND id != %s", 
                                    (new_username, CURRENT_USER['id']))
                            if existing:
                                sg.popup_error('Username already taken!', title='Error')
                                continue
                
                            execute(f"UPDATE {user_table} SET username = %s WHERE id = %s", 
                                    (new_username, CURRENT_USER['id']))
                            CURRENT_USER['username'] = new_username
                            sg.popup_ok('✅ Username updated successfully!', title='Success')
            
                        # Change password if provided
                        if current_password:
                            if not new_password or not confirm_password:
                                sg.popup_error('Please enter both new password and confirmation!', title='Error')
                                continue
                
                            if new_password != confirm_password:
                                sg.popup_error('New passwords do not match!', title='Error')
                                continue
                
                            if len(new_password) < 6:
                                sg.popup_error('Password must be at least 6 characters!', title='Error')
                                continue
                
                            # Verify current password (FIXED: use user_table variable)
                            user = fetch_one(f"SELECT password_hash FROM {user_table} WHERE id = %s", 
                                        (CURRENT_USER['id'],))
                
                            # FIXED: Direct hash comparison instead of verify_password
                            if not user or user['password_hash'] != hash_password(current_password):
                                sg.popup_error('Current password is incorrect!', title='Error')
                                continue
                
                            # Update password
                            new_hash = hash_password(new_password)
                            execute(f"UPDATE {user_table} SET password_hash = %s WHERE id = %s", 
                                    (new_hash, CURRENT_USER['id']))

                            sg.popup_ok('✅ Password updated successfully!', title='Success')
            
                        # Clear fields after successful update
                        window['new_username'].update('')
                        window['current_password'].update('')
                        window['new_password'].update('')
                        window['confirm_password'].update('')
            
                    except Exception as e:
                        sg.popup_error(f'Error updating account: {e}', title='Error')
                        traceback.print_exc()          

            # ============================================================
            # ADMIN HOME
            # ============================================================
            elif window_type == 'admin_home':
                if event == 'Logout':
                    if sg.popup_yes_no('Logout?', title='Confirm') == 'Yes':
                        CURRENT_USER = None
                        CURRENT_ROLE = None
                        window.close()
                        window = create_role_selection_window()
                        window_type = 'role_selection'
                
                elif event == 'dashboard':
                    try:
                        stats = {
                            'total_students': fetch_one("SELECT COUNT(*) as count FROM students")['count'],
                            'total_donors': fetch_one("SELECT COUNT(*) as count FROM donors")['count'],
                            'total_scholarships': fetch_one("SELECT COUNT(*) as count FROM scholarships")['count'],
                            'total_applications': fetch_one("SELECT COUNT(*) as count FROM applications")['count'],
                        }
                        
                        message = f"""
=== SYSTEM STATISTICS ===

👥 Total Students: {stats['total_students']}
💼 Total Donors: {stats['total_donors']}
🎓 Total Scholarships: {stats['total_scholarships']}
📝 Total Applications: {stats['total_applications']}
                        """
                        
                        sg.popup_scrolled(message, title='System Dashboard', size=(50, 15))
                    except Exception as e:
                        sg.popup_error(f'Error loading dashboard: {e}', title='Error')
                        traceback.print_exc()
                else:
                    sg.popup_ok(f'Feature "{event}" coming soon!', title='Coming Soon')
            # ============================================================
            # BROWSE SCHOLARSHIPS
            # ============================================================
            elif window_type == 'browse_scholarships':
                scholarships = window.metadata.get('scholarships', []) if window and hasattr(window, 'metadata') else []
    
                if event in (sg.WINDOW_CLOSED, 'back'):
                    window.close()
                    window = create_student_home_window()
                    window_type = 'student_home'
    
                elif event == 'view_scholarship':
                    selected = values.get('scholarship_table') if values else []
                    if selected and len(selected) > 0:
                        index = selected[0]
                        if 0 <= index < len(scholarships):
                            sch_id = scholarships[index]['id']
                            new_win = create_enhanced_scholarship_details_window(sch_id)
                            if new_win:
                                window.close()
                                window = new_win
                                window_type = 'scholarship_details'
                        else:
                            sg.popup_error('Invalid scholarship selection', title='Error')
                    else:
                        sg.popup_ok('Please select a scholarship first', title='No Selection')
    
                elif event == 'check_eligibility':
                    selected = values.get('scholarship_table') if values else []
                    if selected and len(selected) > 0:
                        index = selected[0]
                        if scholarships and 0 <= index < len(scholarships):
                            sch = scholarships[index]
                
                # Get student
                            student = fetch_one("SELECT id FROM students WHERE student_user_id = %s", 
                                            (CURRENT_USER['id'],))
                
                            if student:
                                eligible, reasons, criteria = check_student_eligibility(
                                    student['id'], sch['id']
                                )
                    
                                criteria_text = format_criteria_display({
                                    'min_gpa': sch.get('min_gpa'),
                                    'required_major': sch.get('required_major'),
                                    'need_based': sch.get('need_based'),
                                    'criterion_text': sch.get('criterion_text')
                                })
                    
                                if eligible:
                                    message = f"✅ ELIGIBLE\n\n{sch['title']}\n\n" \
                                            f"Requirements:\n{criteria_text}\n\n" \
                                            f"You meet all requirements!"
                                    sg.popup_ok(message, title='Eligibility Check', 
                                            button_color=('#FFFFFF', '#4CAF50'))
                                else:
                                    reasons_text = "\n".join(f"  • {r}" for r in reasons)
                                    message = f"⚠️ MAY NOT QUALIFY\n\n{sch['title']}\n\n" \
                                            f"Requirements:\n{criteria_text}\n\n" \
                                            f"Issues:\n{reasons_text}\n\n" \
                                            f"You can still apply - the donor will review all applications."
                                    sg.popup_ok(message, title='Eligibility Check',
                                            button_color=('#FFFFFF', '#F57C00'))
                            else:
                                sg.popup_ok('Please complete your profile first to check eligibility.', 
                                        title='Profile Incomplete')
                    else:
                        sg.popup_ok('Please select a scholarship first', title='No Selection')
    
                elif event == 'apply_now':
                    selected = values.get('scholarship_table') if values else []
                    if selected and len(selected) > 0:
                        index = selected[0]
                        if scholarships and 0 <= index < len(scholarships):
                            sch_id = scholarships[index]['id']
                            print(f"Applying for scholarship ID: {sch_id}")
                
                            new_win = create_enhanced_apply_scholarship_window(sch_id)
                            if new_win:
                                window.close()
                                window = new_win
                                window_type = 'apply_scholarship'
                            else:
                                sg.popup_error('Could not open apply window.', title='Error')
                        else:
                            sg.popup_error('Invalid scholarship selection.', title='Error')
                    else:
                        sg.popup_ok('Please select a scholarship first.', title='No Selection')



            # ============================================================
            # WINDOW TYPE: SCHOLARSHIP DETAILS
            # ============================================================
            elif window_type == 'scholarship_details':
                sch_id = None
                if hasattr(window, 'metadata'):
                    sch_id = window.metadata.get('scholarship_id')

                if event in (sg.WINDOW_CLOSED, 'back'):
                    window.close()
                    # Return to browse scholarships
                    window = create_enhanced_browse_scholarships_window()
                    window_type = 'browse_scholarships'

                elif event == 'apply_now':
                    if sch_id:
                        new_win = create_apply_scholarship_window(sch_id)
                        if new_win:
                            window.close()
                            window = new_win
                            window_type = 'apply_scholarship'
                        else:
                            sg.popup_error("Failed to open apply window", title="Error")
                    else:
                        sg.popup_error("Scholarship ID missing — cannot apply.", title="Error")                     

            # ============================================================
            # APPLY FOR SCHOLARSHIP
            # ============================================================
            elif window_type == 'apply_scholarship':
                if event in (sg.WINDOW_CLOSED, 'Cancel'):
                    window.close()
                    window = create_enhanced_browse_scholarships_window()
                    window_type = 'browse_scholarships'
    
                elif event == 'submit':
                    application_message = values['application_message'].strip()
        
                    if not application_message or len(application_message) < 50:
                        window['status'].update('❌ Application message must be at least 50 characters')
                        continue
        
                    try:
                        # Get student ID
                        student = fetch_one("SELECT id FROM students WHERE student_user_id = %s", 
                                        (CURRENT_USER['id'],))
            
                        if not student:
                            sg.popup_error('Student profile not found!', title='Error')
                            continue
            
            # Get scholarship_id from window metadata
                        scholarship_id = window.metadata.get('scholarship_id') if hasattr(window, 'metadata') else None
            
                        if not scholarship_id:
                            sg.popup_error('Invalid scholarship reference!', title='Error')
                            window.close()
                            window = create_enhanced_browse_scholarships_window()
                            window_type = 'browse_scholarships'
                            continue
            
                        # Submit application
                        success, message = submit_application_with_checks(
                            student['id'], scholarship_id, application_message
                        )
            
                        if success:
                            sg.popup_ok(
                                '✅ Application Submitted Successfully!\n\n'
                                'Your application has been sent to the donor.\n'
                                'You can track its status in "My Applications".',
                                title='Success',
                                button_color=('#FFFFFF', '#4CAF50')
                            )
                
                            window.close()
                            window = create_enhanced_browse_scholarships_window()
                            window_type = 'browse_scholarships'
                        else:
                            window['status'].update(f'❌ {message}')
            
                    except Exception as e:
                        sg.popup_error(f'Error submitting application: {e}', title='Error')
                        traceback.print_exc()                                         
            # ============================================================
            # MY APPLICATIONS
            # ============================================================
            elif window_type == 'my_applications':
                if event == '← Back':
                    window.close()
                    window = create_student_home_window()
                    window_type = 'student_home'
    
                elif event == 'Refresh':
                    window.close()
                    window = create_my_applications_window()
                    window_type = 'my_applications'
    
                elif event == 'View Details':
                    selected = values.get('applications_table')
                    if selected:
                        try:
                            row_index = selected[0]
                            application_id = window['applications_table'].get()[row_index][0]
                
                            details = fetch_one("""
                                SELECT a.*, s.title, s.amount, s.description, s.requirements,
                                    d.name as donor_name, d.contact_email
                                FROM applications a
                                JOIN scholarships s ON a.scholarship_id = s.id
                                JOIN donors d ON s.donor_id = d.id
                                WHERE a.id = %s
                            """, (application_id,))
                
                            if details:
                                applied_date = details['date_applied'].strftime('%B %d, %Y at %I:%M %p') if details['date_applied'] else 'N/A'
                                reviewed_date = details['date_reviewed'].strftime('%B %d, %Y') if details['date_reviewed'] else 'Not reviewed yet'
                    
                                message = f"""
            APPLICATION DETAILS

            Scholarship: {details['title']}
            Amount: ${float(details['amount']):,.2f}
            Donor: {details['donor_name']}

            Status: {details['status'].upper()}
            Applied: {applied_date}
            Reviewed: {reviewed_date}

            Your Application Message:
            {details['application_message'] or 'No message provided'}

            ---
            Scholarship Description:
            {details['description'] or 'No description'}
            """
                                sg.popup_scrolled(message, title='Application Details', size=(70, 30))
                        except Exception as e:
                            sg.popup_error(f'Error loading details: {e}', title='Error')
                            traceback.print_exc()
                    else:
                        sg.popup_ok('Please select an application first', title='No Selection')         
            # ============================================================
            # CREATE SCHOLARSHIP (DONOR)
            # ============================================================
            elif window_type == 'create_scholarship':
                if event in (sg.WINDOW_CLOSED, 'Cancel'):
                    is_update_mode = (window is not None and 
                                     hasattr(window, 'metadata') and 
                                     window.metadata.get('update_id'))
                    window.close()
        
                    if is_update_mode:
                        window = create_my_scholarships_window()
                        window_type = 'my_scholarships'
                    else:
                        window = create_donor_home_window()
                        window_type = 'donor_home'
                    continue
    
                elif event == 'create_scholarship':
                    if not values or not window:
                        continue
        
                    title = values['title'].strip()
                    amount = values['amount'].strip()
                    deadline = values['deadline'].strip()
                    description = values['description'].strip()
                    is_active = values['active']
        
        # NEW: Get structured criteria
                    min_gpa = values['min_gpa'].strip()
                    required_major = values['required_major'].strip()
                    need_based = values['need_based']
                    criterion_text = values['criterion_text'].strip()
        
        # Validation
                    if not title:
                        window['status'].update('❌ Please enter scholarship title')
                        continue
        
                    if not amount:
                        window['status'].update('❌ Please enter scholarship amount')
                        continue
        
                    try:
                        amount_float = float(amount)
                        if amount_float <= 0:
                            window['status'].update('❌ Amount must be greater than 0')
                            continue
                    except ValueError:
                        window['status'].update('❌ Invalid amount format')
                        continue
        
                    if not description:
                        window['status'].update('❌ Please provide a description')
                        continue
        
        # Validate GPA if provided
                    gpa_float = None
                    if min_gpa:
                        try:
                            gpa_float = float(min_gpa)
                            if gpa_float < 0 or gpa_float > 4.0:
                                window['status'].update('❌ GPA must be between 0.0 and 4.0')
                                continue
                        except ValueError:
                            window['status'].update('❌ Invalid GPA format')
                            continue
        
        # Validate deadline if provided
                    deadline_date = None
                    if deadline:
                        try:
                            deadline_date = datetime.strptime(deadline, '%Y-%m-%d').date()
                            if deadline_date < datetime.now().date():
                                window['status'].update('❌ Deadline cannot be in the past')
                                continue
                        except ValueError:
                            window['status'].update('❌ Invalid deadline format (use YYYY-MM-DD)')
                            continue
        
                    try:
            # Get donor ID
                        donor = fetch_one("SELECT id FROM donors WHERE donor_user_id = %s", 
                            (CURRENT_USER['id'],))
            
                        if not donor:
                            sg.popup_error('Donor profile not found!', title='Error')
                            continue
            
            # Check if update mode
                        scholarship_id = None
                        if hasattr(window, 'metadata') and window.metadata:
                            scholarship_id = window.metadata.get('update_id')
            
            # Save scholarship with criteria
                        success, sch_id, message = save_scholarship_with_criteria(
                            donor['id'], title, description, amount_float, deadline_date,
                            is_active, gpa_float, required_major, need_based, criterion_text,
                            scholarship_id
                        )
            
                        if success:
                            action = "Updated" if scholarship_id else "Created"
                            sg.popup_ok(
                                f'✅ Scholarship {action} Successfully!\n\n'
                                f'Title: {title}\n'
                                f'Amount: ${amount_float:,.2f}\n\n'
                                'Students can now browse and apply for this scholarship.',
                                title='Success',
                                button_color=('#FFFFFF', '#FF9800')
                            )
                
                            window.close()
                            if scholarship_id:
                                window = create_my_scholarships_window()
                                window_type = 'my_scholarships'
                            else:
                                window = create_donor_home_window()
                                window_type = 'donor_home'
                        else:
                            window['status'].update(f'❌ {message}')
            
                    except Exception as e:
                        sg.popup_error(f'Error saving scholarship: {e}', title='Error')
                        traceback.print_exc()           
            # ============================================================
            # MY SCHOLARSHIPS (DONOR)
            # ============================================================
            elif window_type == 'my_scholarships':
                if event in (sg.WINDOW_CLOSED, '← Back'):
                    window.close()
                    window = create_donor_home_window()
                    window_type = 'donor_home'
    
                elif event == 'update_scholarship':
                    selected = values.get('scholarships_table')
                    if selected and len(selected) > 0:
                        try:
                            row_index = selected[0]
                            scholarships_data = window.metadata.get('scholarships_data', [])
                
                            if scholarships_data and row_index < len(scholarships_data):
                                sch_id = scholarships_data[row_index]['id']
                                print(f"Opening scholarship ID for edit: {sch_id}")
                    
                    # Use enhanced scholarship window
                                new_win = create_enhanced_scholarship_window(sch_id)
                                if new_win:
                                    window.close()
                                    window = new_win
                                    window_type = 'create_scholarship'
                                else:
                                    sg.popup_error('Failed to open edit window', title='Error')
                            else:
                                sg.popup_error('Invalid scholarship selection', title='Error')
            
                        except Exception as e:
                            sg.popup_error(f'Error opening scholarship: {e}', title='Error')
                            traceback.print_exc()
                    else:
                        sg.popup_ok('Please select a scholarship first', title='No Selection')




            # ============================================================
            # EDIT SCHOLARSHIP (DONOR)
            # ============================================================
            elif window_type == 'edit_scholarship':
                if event in (sg.WINDOW_CLOSED, 'Cancel'):
                    window.close()
                    window = create_my_scholarships_window()
                    window_type = 'my_scholarships'

                elif event == 'Save Changes':
                    try:
                        # Get values
                        title = values['title'].strip()
                        amount = values['amount'].strip()
                        deadline = values['deadline'].strip()
                        description = values['description'].strip()
                        requirements = values['requirements'].strip()
                        is_active = values['is_active']
            
                        # Validate
                        if not title:
                            sg.popup_error('Please enter a scholarship title!', title='Validation Error')
                            continue
            
                        if not amount:
                            sg.popup_error('Please enter an amount!', title='Validation Error')
                            continue
            
                        try:
                            amount_float = float(amount)
                            if amount_float <= 0:
                                sg.popup_error('Amount must be greater than 0!', title='Validation Error')
                                continue
                        except ValueError:
                            sg.popup_error('Please enter a valid amount!', title='Validation Error')
                            continue
            
            # Parse deadline
                        deadline_date = None
                        if deadline:
                            try:
                                deadline_date = datetime.strptime(deadline, '%Y-%m-%d').date()
                    # Check if deadline is in the past
                                if deadline_date < datetime.now().date():
                                    response = sg.popup_yes_no(
                                        'Warning: The deadline is in the past.\n'
                                        'Do you want to continue?',
                                        title='Past Deadline'
                                    )
                                    if response == 'No':
                                        continue
                            except ValueError:
                                sg.popup_error('Invalid date format! Please use YYYY-MM-DD', title='Validation Error')
                                continue
            
            # Get scholarship ID from metadata
                        scholarship_id = window.metadata.get('scholarship_id')
                        if not scholarship_id:
                            sg.popup_error('Scholarship ID missing!', title='Error')
                            continue
            
            # Update scholarship
                        execute("""
                            UPDATE scholarships
                            SET title = %s, 
                                amount = %s, 
                                deadline = %s, 
                                description = %s, 
                                requirements = %s, 
                                is_active = %s
                            WHERE id = %s
                        """, (
                            title,
                            amount_float,
                            deadline_date,
                            description,
                            requirements,
                            is_active,
                            scholarship_id
                        ))
            
                        sg.popup_ok(
                            '✅ Scholarship Updated Successfully!\n\n'
                            'Your changes have been saved.',
                            title='Success',
                            button_color=('#FFFFFF', '#4CAF50')
                        )
            
                        window.close()
                        window = create_my_scholarships_window()
                        window_type = 'my_scholarships'
            
                    except Exception as e:
                        sg.popup_error(f'Error updating scholarship: {e}', title='Error')
                        traceback.print_exc()                  
            # ============================================================
            # VIEW APPLICANTS (DONOR)
            # ============================================================
            elif window_type == 'view_applicants':
                if event in (sg.WINDOW_CLOSED, '← Back'):
                    window.close()
                    window = create_donor_home_window()
                    window_type = 'donor_home'
    
                elif event == 'View Details':
                    selected = values.get('applicants_table')
                    if selected and len(selected) > 0:
                        try:
                            row_index = selected[0]
                            applicants_data = window.metadata.get('applicants_data', [])
                
                            if applicants_data and row_index < len(applicants_data):
                                app = applicants_data[row_index]
                    
                                # Format details (same as before, but with eligibility info)
                                name = f"{app['first_name']} {app['last_name']}" if app['first_name'] else 'N/A'
                                gpa = f"{float(app['gpa']):.2f}" if app['gpa'] else 'N/A'
                                email = app['email'] or 'N/A'
                                phone = app['phone'] or 'N/A'
                                program = app['program'] or 'N/A'
                    
                                applied_date = app['date_applied'].strftime('%B %d, %Y at %I:%M %p') if app['date_applied'] else 'N/A'
                    
                                status = app['status'].upper() if app['status'] else 'PENDING'
                                status_emoji = {'PENDING': '🟡', 'APPROVED': '🟢', 'REJECTED': '🔴'}.get(status, '')
                    
                                scholarship_name = app.get('scholarship_title', 'N/A')
                    
                                # Check eligibility
                                eligible, reasons, _ = check_student_eligibility(
                                    app['student_id'], app['scholarship_id']
                                )
                                eligibility_status = "✅ Meets all requirements" if eligible else "⚠️ May not meet all requirements"
                                if not eligible and reasons:
                                    eligibility_status += ":\n" + "\n".join(f"  • {r}" for r in reasons)
                    
                                message = f"""
╔══════════════════════════════════════════════════════════╗
║              APPLICATION DETAILS                          ║
╚══════════════════════════════════════════════════════════╝

📚 SCHOLARSHIP: {scholarship_name if scholarship_name != 'N/A' else 'Current Scholarship'}

┌─ STUDENT INFORMATION ─────────────────────────────────────┐
│ Name:        {name}
│ Email:       {email}
│ Phone:       {phone}
│ 
│ Program:     {program}
│ GPA:         {gpa}
└───────────────────────────────────────────────────────────┘

┌─ ELIGIBILITY CHECK ───────────────────────────────────────┐
│ {eligibility_status}
└───────────────────────────────────────────────────────────┘

┌─ APPLICATION STATUS ──────────────────────────────────────┐
│ Status:      {status_emoji} {status}
│ Applied:     {applied_date}
└───────────────────────────────────────────────────────────┘

┌─ STUDENT'S APPLICATION MESSAGE ───────────────────────────┐
│
{app['application_message'] or 'No message provided'}
│
└───────────────────────────────────────────────────────────┘
"""
                                sg.popup_scrolled(message, title=f'Application Details - {name}', 
                                                size=(80, 40), font=('Courier', 10))
            
                        except Exception as e:
                            sg.popup_error(f'Error loading details: {e}', title='Error')
                            traceback.print_exc()
                    else:
                        sg.popup_ok('Please select an applicant first', title='No Selection')
    
                elif event == 'Approve':
                    selected = values.get('applicants_table')
                    if selected and len(selected) > 0:
                        try:
                            row_index = selected[0]
                            applicants_data = window.metadata.get('applicants_data', [])

                            if applicants_data and row_index < len(applicants_data):
                                app = applicants_data[row_index]
                                application_id = app['id']
                                scholarship_id = app['scholarship_id']
                                student_name = f"{app['first_name']} {app['last_name']}"

                                if app['status'] != 'pending':
                                    sg.popup_ok(f'This application is already {app["status"].upper()}.', 
                               title='Cannot Approve')
                                    continue

                                response = sg.popup_yes_no(
                                    f'Approve application from {student_name}?\n\n'
                                    '⚠️ This will automatically:\n'
                                    '  1. REJECT all other applicants for this scholarship\n'
                                    '  2. CREATE an award record for payment tracking\n\n'
                                    'Are you sure?',
                                    title='Confirm Approval',
                                    button_color=('#FFFFFF', '#4CAF50')
                                )

                                if response == 'Yes':
                                    # Step 1: Approve application
                                    execute("""
                                        UPDATE applications 
                                        SET status = 'approved', date_reviewed = %s 
                                        WHERE id = %s
                                    """, (datetime.now(), application_id))

                                    # Step 2: Reject other applications
                                    execute("""
                                        UPDATE applications 
                                        SET status = 'rejected', date_reviewed = %s 
                                        WHERE scholarship_id = %s AND id != %s AND status = 'pending'
                                    """, (datetime.now(), scholarship_id, application_id))
                    
                                    # Step 3: Create award
                                    success, message = create_award_record_for_approved_application(application_id)
                    
                    # Step 4: Show appropriate message
                                    if success:
                                        sg.popup_ok(
                                            f'✅ Application APPROVED!\n\n'
                                            f'Student: {student_name}\n\n'
                                            f'{message}\n\n'
                                            'All other pending applications have been rejected.\n'
                                            'You can view the award in "View Awards & Payments".',
                                            title='Success',
                            button_color=('#FFFFFF', '#4CAF50')
                                        )
                                    else:
                                        sg.popup_warning(
                                            f'⚠️ Application APPROVED but award creation had an issue:\n\n'
                                            f'{message}\n\n'
                                            'The application is still approved, but you may need to '
                                            'manually create the award record.',
                                            title='Partial Success'
                                        )
                    
                                    # ✅ FIXED: Always refresh window after approval (moved outside if/else)
                                    sch_id = window.metadata.get('scholarship_id')
                                    window.close()
                                    window = create_enhanced_view_applicants_window(sch_id)  # ✅ FIXED: Correct function name
                                    window_type = 'view_applicants'

                        except Exception as e:
                            sg.popup_error(f'Error approving application: {e}', title='Error')
                            traceback.print_exc()
                    else:
                        sg.popup_ok('Please select an applicant first', title='No Selection')               
                elif event == 'Reject':
                    # Same as before (no changes needed)
                    selected = values.get('applicants_table')
                    if selected and len(selected) > 0:
                        try:
                            row_index = selected[0]
                            applicants_data = window.metadata.get('applicants_data', [])
                
                            if applicants_data and row_index < len(applicants_data):
                                app = applicants_data[row_index]
                                application_id = app['id']
                                student_name = f"{app['first_name']} {app['last_name']}"
                    
                                if app['status'] == 'rejected':
                                    sg.popup_ok('This application is already REJECTED.', title='Already Rejected')
                                    continue
                    
                                if app['status'] == 'approved':
                                    sg.popup_ok('This application is already APPROVED.\nYou cannot reject an approved application.', 
                                            title='Cannot Reject')
                                    continue
                    
                                response = sg.popup_yes_no(f'Reject application from {student_name}?', 
                                                        title='Confirm Rejection',
                                                        button_color=('#FFFFFF', '#F44336'))
                    
                                if response == 'Yes':
                                    execute("""
                                        UPDATE applications 
                                        SET status = 'rejected', date_reviewed = %s 
                                        WHERE id = %s
                                    """, (datetime.now(), application_id))
                        
                                    sg.popup_ok('Application rejected.', title='Rejected',
                                            button_color=('#FFFFFF', '#F44336'))
                        
                                    # Refresh window
                                    sch_id = window.metadata.get('scholarship_id')
                                    window.close()
                                    window = create_enhanced_view_applicants_window(sch_id)
                                    window_type = 'view_applicants'
            
                        except Exception as e:
                            sg.popup_error(f'Error rejecting application: {e}', title='Error')
                            traceback.print_exc()
                    else:
                        sg.popup_ok('Please select an applicant first', title='No Selection')
    
                elif event == 'View Award':
                    selected = values.get('applicants_table')
                    if selected and len(selected) > 0:
                        try:
                            row_index = selected[0]
                            applicants_data = window.metadata.get('applicants_data', [])
                
                            if applicants_data and row_index < len(applicants_data):
                                app = applicants_data[row_index]
                    
                                if app.get('award_id'):
                                    award_win = create_view_award_window(app['id'])
                                    if award_win:
                                        while True:
                                            ev, vals = award_win.read()
                                            if ev in (sg.WINDOW_CLOSED, 'Close'):
                                                award_win.close()
                                                break
                                else:
                                    sg.popup_ok('No award record exists for this application yet.\n\n'
                                            'Awards are created when an application is approved.',
                                            title='No Award')
            
                        except Exception as e:
                            sg.popup_error(f'Error viewing award: {e}', title='Error')
                            traceback.print_exc()
                    else:
                        sg.popup_ok('Please select an applicant first', title='No Selection')

            elif window_type == 'view_awards':
                if event in (sg.WINDOW_CLOSED, '← Back'):
                    window.close()
                    window = create_donor_home_window()
                    window_type = 'donor_home'
    
                elif event == 'View Details':
                    selected = values.get('awards_table')
                    if selected and len(selected) > 0:
                        try:
                            row_index = selected[0]
                            awards_data = window.metadata.get('awards_data', [])
                
                            if awards_data and row_index < len(awards_data):
                                award = awards_data[row_index]
                                show_award_details(award['id'], awards_data)
                        except Exception as e:
                            sg.popup_error(f'Error: {e}', title='Error')
                    else:
                        sg.popup_ok('Please select an award first', title='No Selection')
    
                elif event == 'Mark as Paid':
                    selected = values.get('awards_table')
                    if selected and len(selected) > 0:
                        try:
                            row_index = selected[0]
                            awards_data = window.metadata.get('awards_data', [])
                
                            if awards_data and row_index < len(awards_data):
                                award = awards_data[row_index]
                    
                                if award['payment_status'] == 'completed':
                                    sg.popup_ok('This award is already marked as paid.', title='Already Paid')
                                    continue
                    
                    # Ask for payment details
                                layout = [
                                    [sg.Text('Mark Award as Paid', font=('Arial', 14, 'bold'))],
                                    [sg.Text(f"Student: {award['first_name']} {award['last_name']}")],
                                    [sg.Text(f"Amount: ${float(award['amount']):,.2f}")],
                                    [sg.HorizontalSeparator()],
                                    [sg.Text('Payment Method:'), 
                                    sg.Combo(['Bank Transfer', 'Check', 'Direct Deposit', 'Cash', 'Other'], 
                                            key='method', default_value='Bank Transfer', size=(20,1))],
                                    [sg.Text('Reference Number:'), 
                                    sg.Input(key='reference', size=(30,1))],
                                    [sg.Button('Mark as Paid', button_color=('#FFFFFF', '#4CAF50')),
                                    sg.Button('Cancel')]
                                ]
                    
                                pay_window = sg.Window('Payment Details', layout, modal=True)
                    
                                while True:
                                    pay_event, pay_values = pay_window.read()
                        
                                    if pay_event in (sg.WINDOW_CLOSED, 'Cancel'):
                                        pay_window.close()
                                        break
                        
                                    elif pay_event == 'Mark as Paid':
                                        method = pay_values['method']
                                        reference = pay_values['reference'].strip()
                            
                                        if not reference:
                                            sg.popup_error('Please enter a reference number!', title='Required')
                                            continue
                            
                            # Update award
                                        execute("""
                                            UPDATE awards
                                            SET payment_status = 'completed',
                                                payment_method = %s,
                                                payment_reference = %s,
                                                disbursement_date = %s,
                                                notes = CONCAT(COALESCE(notes, ''), %s)
                                            WHERE id = %s
                                        """, (method, reference, datetime.now().date(),
                                            f" | Marked as paid on {datetime.now().strftime('%Y-%m-%d %H:%M')}",
                                            award['id']))
                            
                                        sg.popup_ok('✅ Payment recorded successfully!', 
                                                title='Success',
                                                button_color=('#FFFFFF', '#4CAF50'))
                            
                                        pay_window.close()
                            
                            # Refresh awards window
                                        window.close()
                                        window = create_view_awards_window()
                                        window_type = 'view_awards'
                                        break
            
                        except Exception as e:
                            sg.popup_error(f'Error: {e}', title='Error')
                            traceback.print_exc()
                    else:
                        sg.popup_ok('Please select an award first', title='No Selection')
    
                elif event == 'Refresh':
                    window.close()
                    window = create_view_awards_window()
                    window_type = 'view_awards'

        except Exception as e:
            print(f"ERROR in main loop: {e}")
            traceback.print_exc()
            sg.popup_error(f'An error occurred:\n{e}', title='Error')

    # Clean up when exiting
    try:
        window.close()
    except:
        pass
# ============================================================

if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print(f"FATAL ERROR: {e}")
        traceback.print_exc()
        sg.popup_error(f'A fatal error occurred:\n{e}', title='Fatal Error')
        