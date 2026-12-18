import os
import sqlite3
from datetime import date, datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, g
try:
    from werkzeug.security import generate_password_hash, check_password_hash  # type: ignore[import-not-found]
except ImportError:
    import hashlib
    import hmac
    import secrets

    def generate_password_hash(password):
        salt = secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200000).hex()
        return f"pbkdf2_sha256${salt}${digest}"

    def check_password_hash(password_hash, password):
        try:
            method, salt, digest = password_hash.split("$", 2)
            if method != "pbkdf2_sha256":
                return False
            candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200000).hex()
            return hmac.compare_digest(candidate, digest)
        except (AttributeError, ValueError):
            return False

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.path.join(BASE_DIR, "BabakMed.db")
LEGACY_DATABASE = os.path.join(BASE_DIR, "medistock.db")

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-development-secret")
app.config["DATABASE"] = DATABASE

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()

@app.context_processor
def inject_current_date():
    return {"today": date.today().isoformat()}

def migrate_legacy_database():
    if os.path.exists(DATABASE) or not os.path.exists(LEGACY_DATABASE):
        return
    try:
        os.rename(LEGACY_DATABASE, DATABASE)
    except (FileExistsError, FileNotFoundError):
        if not os.path.exists(DATABASE):
            raise

def init_db():
    migrate_legacy_database()
    db = sqlite3.connect(DATABASE)
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin','staff'))
    );
    CREATE TABLE IF NOT EXISTS medicines (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        category TEXT NOT NULL DEFAULT 'Other',
        generic_name TEXT NOT NULL,
        brand_name TEXT DEFAULT '',
        strength TEXT NOT NULL,
        dosage_form TEXT NOT NULL,
        unit TEXT NOT NULL DEFAULT 'pieces',
        quantity INTEGER NOT NULL DEFAULT 0 CHECK(quantity >= 0),
        reorder_level INTEGER NOT NULL DEFAULT 10 CHECK(reorder_level >= 0),
        description TEXT DEFAULT '',
        expiry_date TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(generic_name, brand_name, strength, dosage_form)
    );
    CREATE TABLE IF NOT EXISTS stock_movements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        medicine_id INTEGER NOT NULL REFERENCES medicines(id),
        change_amount INTEGER NOT NULL,
        resulting_quantity INTEGER NOT NULL,
        reason TEXT NOT NULL,
        changed_by INTEGER REFERENCES users(id),
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """)
    # Upgrade databases created by the earlier starter version.
    columns = [row[1] for row in db.execute("PRAGMA table_info(medicines)").fetchall()]
    if "category" not in columns:
        db.execute("ALTER TABLE medicines ADD COLUMN category TEXT NOT NULL DEFAULT 'Other'")
    if "expiry_date" not in columns:
        db.execute("ALTER TABLE medicines ADD COLUMN expiry_date TEXT")
    if "description" not in columns:
        if "notes" in columns:
            db.execute("ALTER TABLE medicines RENAME COLUMN notes TO description")
        else:
            db.execute("ALTER TABLE medicines ADD COLUMN description TEXT DEFAULT ''")
    db.commit()
    db.close()

@app.before_request
def ensure_db():
    if not os.path.exists(DATABASE):
        init_db()

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped

def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Admin access is required for that action.", "error")
            return redirect(url_for("dashboard"))
        return view(*args, **kwargs)
    return wrapped

@app.route("/setup", methods=["GET", "POST"])
def setup():
    db = get_db()
    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return redirect(url_for("login"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")
        if len(username) < 3 or len(password) < 8:
            flash("Use a username of at least 3 characters and password of at least 8 characters.", "error")
        elif password != confirm:
            flash("Passwords do not match.", "error")
        else:
            db.execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                       (username, generate_password_hash(password), "admin"))
            db.commit()
            flash("Admin account created. Please log in.", "success")
            return redirect(url_for("login"))
    return render_template("setup.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    db = get_db()
    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        return redirect(url_for("setup"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]
            return redirect(url_for("dashboard"))
        flash("Incorrect username or password.", "error")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/")
@login_required
def dashboard():
    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM medicines").fetchone()[0]
    units = db.execute("SELECT COALESCE(SUM(quantity),0) FROM medicines").fetchone()[0]
    low = db.execute("SELECT COUNT(*) FROM medicines WHERE quantity > 0 AND quantity <= reorder_level").fetchone()[0]
    out = db.execute("SELECT COUNT(*) FROM medicines WHERE quantity = 0").fetchone()[0]
    expired = db.execute(
        "SELECT COUNT(*) FROM medicines WHERE expiry_date IS NOT NULL AND expiry_date != '' AND expiry_date < ?",
        (date.today().isoformat(),),
    ).fetchone()[0]
    recent = db.execute("""SELECT m.*, s.created_at AS movement_date, s.change_amount, s.reason
                           FROM stock_movements s JOIN medicines m ON m.id=s.medicine_id
                           ORDER BY s.id DESC LIMIT 5""").fetchall()
    return render_template("dashboard.html", total=total, units=units, low=low, out=out, expired=expired, recent=recent)

@app.route("/reports/stock")
@login_required
def stock_report():
    db = get_db()
    rows = db.execute("""SELECT * FROM medicines
                         ORDER BY category, generic_name, strength, dosage_form""").fetchall()
    return render_template("stock_report.html", medicines=rows)

@app.route("/reports/shortages")
@login_required
def shortage_report():
    db = get_db()
    rows = db.execute("""SELECT * FROM medicines
                         WHERE quantity <= reorder_level
                         ORDER BY CASE WHEN quantity = 0 THEN 0 ELSE 1 END,
                                  quantity, generic_name, strength""").fetchall()
    out = sum(1 for row in rows if row["quantity"] == 0)
    return render_template("shortage_report.html", medicines=rows, out=out, low=len(rows) - out)

@app.route("/medicines")
@login_required
def medicines():
    q = request.args.get("q", "").strip()
    expired_only = request.args.get("expired") == "1"
    db = get_db()
    if expired_only:
        rows = db.execute(
            """SELECT * FROM medicines
               WHERE expiry_date IS NOT NULL AND expiry_date != '' AND expiry_date < ?
               ORDER BY expiry_date, generic_name, strength""",
            (date.today().isoformat(),),
        ).fetchall()
    else:
        rows = db.execute("""SELECT * FROM medicines
                             WHERE generic_name LIKE ? OR brand_name LIKE ? OR strength LIKE ?
                                OR category LIKE ? OR dosage_form LIKE ? OR description LIKE ?
                             ORDER BY generic_name, strength""",
                          (f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%")).fetchall()
    return render_template("medicines.html", medicines=rows, q=q, expired_only=expired_only)

@app.route("/medicines/add", methods=["GET", "POST"])
@admin_required
def add_medicine():
    if request.method == "POST":
        data = medicine_form_data()
        if not data["generic_name"] or not data["strength"] or not data["dosage_form"]:
            flash("Generic name, strength, and dosage form are required.", "error")
            return render_template("medicine_form.html", medicine=data, heading="Add medicine")
        if not valid_expiry_date(data["expiry_date"]):
            flash("Enter a valid expiry date or leave it blank.", "error")
            return render_template("medicine_form.html", medicine=data, heading="Add medicine")
        db = get_db()
        try:
            cur = db.execute("""INSERT INTO medicines
                (category,generic_name,brand_name,strength,dosage_form,unit,quantity,reorder_level,description,expiry_date)
                VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (data["category"], data["generic_name"], data["brand_name"], data["strength"], data["dosage_form"],
                 data["unit"], data["quantity"], data["reorder_level"], data["description"], data["expiry_date"]))
            if data["quantity"] > 0:
                db.execute("""INSERT INTO stock_movements
                    (medicine_id,change_amount,resulting_quantity,reason,changed_by)
                    VALUES(?,?,?,?,?)""",
                    (cur.lastrowid, data["quantity"], data["quantity"], "Initial stock", session["user_id"]))
            db.commit()
            flash("Medicine added successfully.", "success")
            return redirect(url_for("medicines"))
        except sqlite3.IntegrityError:
            flash("This medicine, strength, and dosage form already exists. Add stock to its existing record instead.", "error")
    return render_template("medicine_form.html", medicine={}, heading="Add medicine")

def medicine_form_data():
    def integer(name, default):
        try:
            return max(0, int(request.form.get(name, default)))
        except (TypeError, ValueError):
            return default
    return {
        "category": request.form.get("category", "Other").strip() or "Other",
        "generic_name": request.form.get("generic_name", "").strip(),
        "brand_name": request.form.get("brand_name", "").strip(),
        "strength": request.form.get("strength", "").strip(),
        "dosage_form": request.form.get("dosage_form", "").strip(),
        "unit": request.form.get("unit", "pieces").strip() or "pieces",
        "quantity": integer("quantity", 0),
        "reorder_level": integer("reorder_level", 10),
        "description": request.form.get("description", "").strip(),
        "expiry_date": request.form.get("expiry_date", "").strip()
    }

def valid_expiry_date(value):
    if not value:
        return True
    try:
        return datetime.strptime(value, "%Y-%m-%d").date().isoformat() == value
    except ValueError:
        return False

@app.route("/medicines/<int:medicine_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_medicine(medicine_id):
    db = get_db()
    medicine = db.execute("SELECT * FROM medicines WHERE id=?", (medicine_id,)).fetchone()
    if not medicine:
        flash("Medicine not found.", "error")
        return redirect(url_for("medicines"))
    if request.method == "POST":
        data = medicine_form_data()
        if not data["generic_name"] or not data["strength"] or not data["dosage_form"]:
            flash("Generic name, strength, and dosage form are required.", "error")
            return render_template("medicine_form.html", medicine=data, heading="Edit medicine")
        if not valid_expiry_date(data["expiry_date"]):
            flash("Enter a valid expiry date or leave it blank.", "error")
            return render_template("medicine_form.html", medicine=data, heading="Edit medicine")
        try:
            db.execute("""UPDATE medicines SET category=?,generic_name=?,brand_name=?,strength=?,dosage_form=?,
                unit=?,reorder_level=?,description=?,expiry_date=?,updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                (data["category"],data["generic_name"],data["brand_name"],data["strength"],data["dosage_form"],
                 data["unit"],data["reorder_level"],data["description"],data["expiry_date"],medicine_id))
            db.commit()
            flash("Medicine details updated. Use Adjust stock to change quantity.", "success")
            return redirect(url_for("medicines"))
        except sqlite3.IntegrityError:
            flash("A matching medicine record already exists.", "error")
    return render_template("medicine_form.html", medicine=medicine, heading="Edit medicine")

@app.route("/medicines/<int:medicine_id>/delete", methods=["POST"])
@admin_required
def delete_medicine(medicine_id):
    db = get_db()
    try:
        cursor = db.execute("DELETE FROM medicines WHERE id=?", (medicine_id,))
        if cursor.rowcount == 0:
            flash("Medicine not found.", "error")
        else:
            db.commit()
            flash("Medicine deleted successfully.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("This medicine has stock history and cannot be deleted. Keep it for audit records; adjust its stock to zero instead.", "error")
    return redirect(url_for("medicines"))

@app.route("/medicines/<int:medicine_id>/stock", methods=["GET", "POST"])
@admin_required
def adjust_stock(medicine_id):
    db = get_db()
    medicine = db.execute("SELECT * FROM medicines WHERE id=?", (medicine_id,)).fetchone()
    if not medicine:
        flash("Medicine not found.", "error")
        return redirect(url_for("medicines"))
    if request.method == "POST":
        try:
            change = int(request.form.get("change_amount", "0"))
        except ValueError:
            change = 0
        reason = request.form.get("reason", "").strip()
        new_quantity = medicine["quantity"] + change
        if change == 0 or not reason:
            flash("Enter a non-zero stock change and a reason.", "error")
        elif new_quantity < 0:
            flash("Stock cannot become negative.", "error")
        else:
            db.execute("UPDATE medicines SET quantity=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                       (new_quantity, medicine_id))
            db.execute("""INSERT INTO stock_movements
                (medicine_id,change_amount,resulting_quantity,reason,changed_by)
                VALUES(?,?,?,?,?)""",
                (medicine_id, change, new_quantity, reason, session["user_id"]))
            db.commit()
            flash("Stock updated successfully.", "success")
            return redirect(url_for("medicines"))
    return render_template("stock.html", medicine=medicine)

@app.route("/history")
@login_required
def history():
    db = get_db()
    rows = db.execute("""SELECT s.*,m.generic_name,m.strength,m.dosage_form,u.username
        FROM stock_movements s JOIN medicines m ON m.id=s.medicine_id
        LEFT JOIN users u ON u.id=s.changed_by ORDER BY s.id DESC LIMIT 200""").fetchall()
    return render_template("history.html", movements=rows)

@app.route("/users/add", methods=["GET", "POST"])
@admin_required
def add_user():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "staff")
        if len(username) < 3 or len(password) < 8 or role not in ("admin", "staff"):
            flash("Username must be 3+ characters, password 8+, and role must be valid.", "error")
        else:
            try:
                get_db().execute("INSERT INTO users(username,password_hash,role) VALUES(?,?,?)",
                                 (username, generate_password_hash(password), role))
                get_db().commit()
                flash("User account created.", "success")
                return redirect(url_for("users"))
            except sqlite3.IntegrityError:
                flash("That username is already taken.", "error")
    return render_template("add_user.html")

@app.route("/account", methods=["GET", "POST"])
@login_required
def account():
    username = session.get("username", "")
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()

        if not user or not check_password_hash(user["password_hash"], current_password):
            flash("Your current password is incorrect.", "error")
        elif len(username) < 3:
            flash("Username must be at least 3 characters.", "error")
        elif new_password and len(new_password) < 8:
            flash("New password must be at least 8 characters.", "error")
        elif (new_password or confirm_password) and new_password != confirm_password:
            flash("New passwords do not match.", "error")
        else:
            try:
                if new_password:
                    db.execute("UPDATE users SET username=?,password_hash=? WHERE id=?",
                               (username, generate_password_hash(new_password), user["id"]))
                else:
                    db.execute("UPDATE users SET username=? WHERE id=?", (username, user["id"]))
                db.commit()
                session["username"] = username
                flash("Account updated successfully.", "success")
                return redirect(url_for("account"))
            except sqlite3.IntegrityError:
                flash("That username is already taken.", "error")
    return render_template("account.html", username=username)

@app.route("/users")
@admin_required
def users():
    rows = get_db().execute("SELECT id,username,role FROM users ORDER BY username").fetchall()
    return render_template("users.html", users=rows)

@app.route("/users/<int:user_id>/reset-password", methods=["POST"])
@admin_required
def reset_user_password(user_id):
    password = request.form.get("password", "")
    if user_id == session["user_id"]:
        flash("Use My account to change your own password.", "error")
    elif len(password) < 8:
        flash("Password must be at least 8 characters.", "error")
    else:
        db = get_db()
        user = db.execute("SELECT id FROM users WHERE id=?", (user_id,)).fetchone()
        if not user:
            flash("User account not found.", "error")
        else:
            db.execute("UPDATE users SET password_hash=? WHERE id=?",
                       (generate_password_hash(password), user_id))
            db.commit()
            flash("Password reset successfully.", "success")
    return redirect(url_for("users"))

if __name__ == "__main__":
    init_db()
    # 0.0.0.0 allows other devices on the same trusted local network to connect.
    app.run(host="0.0.0.0", port=5000, debug=False)
