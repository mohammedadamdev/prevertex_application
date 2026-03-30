"""
Prevertex App — Flask app for Prevertex Projects.
Phase 1: Auth and runnable app. Phase 2: Daily site reports and Prevertex UI.
"""
import os
import enum
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".flaskenv"))

from datetime import date, datetime
from flask import Flask, abort, redirect, render_template, request, send_from_directory, url_for
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from sqlalchemy import text
from flask_sqlalchemy import SQLAlchemy
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash, generate_password_hash
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# -----------------------------------------------------------------------------
# App and config
# -----------------------------------------------------------------------------
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY")
if not app.config["SECRET_KEY"]:
    raise ValueError("SECRET_KEY environment variable is required")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL",
    "sqlite:///prevertex.db",
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "instance", "uploads")
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB max per file
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp", "pdf"}

# WhatsApp Configuration
app.config["WHATSAPP_PHONE"] = os.environ.get("WHATSAPP_PHONE", "")  # Format: 919876543210

# Gmail SMTP Configuration
app.config["GMAIL_EMAIL"] = os.environ.get("GMAIL_EMAIL", "manivilla27@gmail.com")
app.config["GMAIL_PASSWORD"] = os.environ.get("GMAIL_PASSWORD", "")  # Use App Password, not regular password

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to access this page."


@app.context_processor
def inject_config():
    phone = app.config.get("WHATSAPP_PHONE", "")
    if phone:
        phone = ''.join(c for c in phone if c.isdigit())
    return dict(
        whatsapp_phone=phone,
        contact_email=app.config.get("GMAIL_EMAIL", ""),
    )


# -----------------------------------------------------------------------------
# Models
# -----------------------------------------------------------------------------
class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    reports = db.relationship("DailySiteReport", backref="user", lazy="dynamic")


class DailySiteReport(db.Model):
    __tablename__ = "daily_site_reports"
    id = db.Column(db.Integer, primary_key=True)
    report_date = db.Column(db.Date, nullable=False)
    site_name = db.Column(db.String(255), nullable=True)
    weather = db.Column(db.Text, nullable=False)
    manpower = db.Column(db.Text, nullable=False)
    progress = db.Column(db.Text, nullable=False)
    incidents = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    attachments = db.relationship("ReportAttachment", backref="report", lazy="dynamic")


class ReportAttachment(db.Model):
    __tablename__ = "report_attachments"
    id = db.Column(db.Integer, primary_key=True)
    report_id = db.Column(db.Integer, db.ForeignKey("daily_site_reports.id"), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


# -----------------------------------------------------------------------------
# Projects & Enquiries (Appaswamy-inspired)
# -----------------------------------------------------------------------------
class Project(db.Model):
    __tablename__ = "projects"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    slug = db.Column(db.String(255), unique=True, nullable=False, index=True)
    location = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(64), nullable=True)  # Ongoing, Completed
    short_description = db.Column(db.String(500), nullable=True)
    description = db.Column(db.Text, nullable=True)
    rera_no = db.Column(db.String(255), nullable=True)
    apartment_types = db.Column(db.String(255), nullable=True)  # e.g. "3 & 4 BHK"
    features_text = db.Column(db.Text, nullable=True)  # newline-separated or bullet list
    specifications_text = db.Column(db.Text, nullable=True)  # markdown or plain
    map_embed_url = db.Column(db.Text, nullable=True)
    image_url = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    enquiries = db.relationship("Enquiry", backref="project", lazy="dynamic")
    faqs = db.relationship("ProjectFAQ", backref="project", lazy="dynamic", order_by="ProjectFAQ.sort_order")
    images = db.relationship("ProjectImage", backref="project", lazy="dynamic", order_by="ProjectImage.sort_order")


class ProjectImage(db.Model):
    __tablename__ = "project_images"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    caption = db.Column(db.String(500), nullable=True)
    sort_order = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ConstructionMedia(db.Model):
    """Gallery for construction photos, site progress, completion photos, etc."""
    __tablename__ = "construction_media"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=True)
    category = db.Column(db.String(64), nullable=True)  # e.g. site_progress, completion, gallery
    filename = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Enquiry(db.Model):
    __tablename__ = "enquiries"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    phone = db.Column(db.String(64), nullable=True)
    budget = db.Column(db.String(128), nullable=True)
    message = db.Column(db.Text, nullable=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class ProjectFAQ(db.Model):
    __tablename__ = "project_faqs"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False)
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=False)
    sort_order = db.Column(db.Integer, default=0)


# -----------------------------------------------------------------------------
# Accounting & Expenses (Multi-tenant)
# -----------------------------------------------------------------------------
class Company(db.Model):
    __tablename__ = "companies"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    address = db.Column(db.Text, nullable=True)
    gstin = db.Column(db.String(20), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Account(db.Model):
    __tablename__ = "accounts"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    code = db.Column(db.String(20), nullable=True)
    account_type = db.Column(db.String(64), nullable=False)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False, index=True)
    is_default = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    company = db.relationship("Company", backref=db.backref("accounts", lazy="dynamic"))


class TaxRate(db.Model):
    __tablename__ = "tax_rates"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    rate = db.Column(db.Float, nullable=False)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    company = db.relationship("Company", backref=db.backref("tax_rates", lazy="dynamic"))


class Vendor(db.Model):
    __tablename__ = "vendors"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(255), nullable=True)
    phone = db.Column(db.String(64), nullable=True)
    address = db.Column(db.Text, nullable=True)
    gstin = db.Column(db.String(20), nullable=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False, index=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    company = db.relationship("Company", backref=db.backref("vendors", lazy="dynamic"))


class ExpenseStatus(enum.Enum):
    DRAFT = "Draft"
    APPROVED = "Approved"
    PARTIALLY_PAID = "Partially Paid"
    PAID = "Paid"


class Expense(db.Model):
    __tablename__ = "expenses"
    id = db.Column(db.Integer, primary_key=True)
    bill_number = db.Column(db.String(100), nullable=True, index=True)
    bill_date = db.Column(db.Date, nullable=False, index=True)
    due_date = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(32), nullable=False, default=ExpenseStatus.DRAFT.value, index=True)
    subtotal = db.Column(db.Float, default=0.0)
    tax_amount = db.Column(db.Float, default=0.0)
    total_amount = db.Column(db.Float, default=0.0)
    amount_paid = db.Column(db.Float, default=0.0)
    outstanding = db.Column(db.Float, default=0.0)
    notes = db.Column(db.Text, nullable=True)
    receipt_file = db.Column(db.String(500), nullable=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False, index=True)
    vendor_id = db.Column(db.Integer, db.ForeignKey("vendors.id"), nullable=True, index=True)
    account_id = db.Column(db.Integer, db.ForeignKey("accounts.id"), nullable=True)
    tax_rate_id = db.Column(db.Integer, db.ForeignKey("tax_rates.id"), nullable=True)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    approved_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (
        db.CheckConstraint("total_amount >= 0", name="ck_expense_total_positive"),
    )
    company = db.relationship("Company", backref=db.backref("expenses", lazy="dynamic"))
    vendor = db.relationship("Vendor", backref=db.backref("expenses", lazy="dynamic"))
    account = db.relationship("Account", foreign_keys=[account_id])
    tax_rate = db.relationship("TaxRate")
    items = db.relationship("ExpenseItem", backref="expense", lazy="dynamic", cascade="all, delete-orphan")
    payments = db.relationship("ExpensePayment", backref="expense", lazy="dynamic", cascade="all, delete-orphan")
    creator = db.relationship("User", foreign_keys=[created_by])
    approver = db.relationship("User", foreign_keys=[approved_by])


class ExpenseItem(db.Model):
    __tablename__ = "expense_items"
    id = db.Column(db.Integer, primary_key=True)
    expense_id = db.Column(db.Integer, db.ForeignKey("expenses.id"), nullable=False)
    description = db.Column(db.String(500), nullable=False)
    quantity = db.Column(db.Float, default=1.0)
    unit_price = db.Column(db.Float, default=0.0)
    amount = db.Column(db.Float, default=0.0)
    account_id = db.Column(db.Integer, db.ForeignKey("accounts.id"), nullable=True)
    account = db.relationship("Account")


class ExpensePayment(db.Model):
    __tablename__ = "expense_payments"
    id = db.Column(db.Integer, primary_key=True)
    expense_id = db.Column(db.Integer, db.ForeignKey("expenses.id"), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    payment_date = db.Column(db.Date, nullable=False)
    payment_method = db.Column(db.String(64), nullable=True)
    reference = db.Column(db.String(255), nullable=True)
    bank_account_id = db.Column(db.Integer, db.ForeignKey("accounts.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    bank_account = db.relationship("Account")


class JournalEntry(db.Model):
    __tablename__ = "journal_entries"
    id = db.Column(db.Integer, primary_key=True)
    entry_date = db.Column(db.Date, nullable=False)
    description = db.Column(db.String(500), nullable=True)
    reference_type = db.Column(db.String(64), nullable=True)
    reference_id = db.Column(db.Integer, nullable=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    company = db.relationship("Company", backref=db.backref("journal_entries", lazy="dynamic"))
    lines = db.relationship("JournalLine", backref="entry", lazy="dynamic", cascade="all, delete-orphan")


class JournalLine(db.Model):
    __tablename__ = "journal_lines"
    id = db.Column(db.Integer, primary_key=True)
    entry_id = db.Column(db.Integer, db.ForeignKey("journal_entries.id"), nullable=False)
    account_id = db.Column(db.Integer, db.ForeignKey("accounts.id"), nullable=False)
    debit = db.Column(db.Float, default=0.0)
    credit = db.Column(db.Float, default=0.0)
    description = db.Column(db.String(500), nullable=True)
    account = db.relationship("Account")


class AuditLog(db.Model):
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    action = db.Column(db.String(64), nullable=False)
    entity_type = db.Column(db.String(64), nullable=False)
    entity_id = db.Column(db.Integer, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    details = db.Column(db.Text, nullable=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user = db.relationship("User")


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (ValueError, TypeError):
        return None


def admin_required(f):
    from functools import wraps
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("login", next=request.url))
        if not getattr(current_user, "is_admin", False):
            abort(403)
        return f(*args, **kwargs)
    return wrapped


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[-1].lower() in ALLOWED_EXTENSIONS


def save_upload(subdir):
    os.makedirs(os.path.join(app.config["UPLOAD_FOLDER"], subdir), exist_ok=True)
    f = request.files.get("file")
    if not f or f.filename == "" or not allowed_file(f.filename):
        return None
    filename = secure_filename(f.filename)
    base, ext = os.path.splitext(filename)
    filename = f"{base}_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}{ext}"
    path = os.path.join(app.config["UPLOAD_FOLDER"], subdir, filename)
    f.save(path)
    return os.path.join(subdir, filename)


def send_enquiry_email(name, email, phone, message, project_name=None):
    """Send enquiry notification to configured Gmail."""
    gmail_email = app.config.get("GMAIL_EMAIL")
    gmail_password = app.config.get("GMAIL_PASSWORD")

    if not gmail_email or not gmail_password:
        return False, "Email not configured"

    subject = f"New Enquiry from {name}" + (f" - {project_name}" if project_name else "")

    body = f"""
New enquiry received from Prevertex website:

Name: {name}
Email: {email}
Phone: {phone or 'Not provided'}
{('Project: ' + project_name) if project_name else ''}

Message:
{message or 'No message provided'}

---
This email was sent automatically from the Prevertex website contact form.
"""

    try:
        msg = MIMEMultipart()
        msg["From"] = gmail_email
        msg["To"] = gmail_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        server = smtplib.SMTP("smtp.gmail.com", 587)
        server.starttls()
        server.login(gmail_email, gmail_password)
        server.sendmail(gmail_email, gmail_email, msg.as_string())
        server.quit()
        return True, None
    except Exception as e:
        return False, str(e)


# -----------------------------------------------------------------------------
# Expense Services (Business Logic)
# -----------------------------------------------------------------------------
def get_default_company():
    company = Company.query.first()
    if not company:
        company = Company(name="Prevertex Projects")
        db.session.add(company)
        db.session.commit()
    return company


def get_or_create_account(company_id, account_type, name):
    acct = Account.query.filter_by(company_id=company_id, account_type=account_type, name=name).first()
    if not acct:
        acct = Account(name=name, account_type=account_type, company_id=company_id, is_default=True)
        db.session.add(acct)
        db.session.flush()
    return acct


def calculate_expense_totals(expense):
    items = ExpenseItem.query.filter_by(expense_id=expense.id).all()
    expense.subtotal = sum(item.amount for item in items)
    if expense.tax_rate_id:
        tr = db.session.get(TaxRate, expense.tax_rate_id)
        expense.tax_amount = round(expense.subtotal * tr.rate / 100, 2) if tr else 0.0
    else:
        expense.tax_amount = 0.0
    expense.total_amount = round(expense.subtotal + expense.tax_amount, 2)
    payments = ExpensePayment.query.filter_by(expense_id=expense.id).all()
    expense.amount_paid = sum(p.amount for p in payments)
    expense.outstanding = round(expense.total_amount - expense.amount_paid, 2)
    if expense.status != ExpenseStatus.DRAFT.value:
        if expense.outstanding <= 0:
            expense.status = ExpenseStatus.PAID.value
        elif expense.amount_paid > 0:
            expense.status = ExpenseStatus.PARTIALLY_PAID.value


def validate_expense_for_approval(expense):
    if expense.status != ExpenseStatus.DRAFT.value:
        return "Expense is not in Draft status."
    if not ExpenseItem.query.filter_by(expense_id=expense.id).first():
        return "Cannot approve expense without line items."
    return None


def approve_expense_action(expense, user_id):
    error = validate_expense_for_approval(expense)
    if error:
        return error
    calculate_expense_totals(expense)
    expense.status = ExpenseStatus.APPROVED.value
    expense.approved_by = user_id
    expense.approved_at = datetime.utcnow()
    try:
        create_approval_journal(expense)
        log_audit("approved", "expense", expense.id, user_id, expense.company_id)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return f"Accounting error: {str(e)}"
    return None


def record_payment_action(expense, amount, payment_date, method=None, reference=None, bank_id=None):
    if expense.status == ExpenseStatus.DRAFT.value:
        return "Approve the expense first."
    if expense.status == ExpenseStatus.PAID.value:
        return "Expense is already fully paid."
    if amount <= 0:
        return "Payment amount must be positive."
    if amount > expense.outstanding + 0.01:
        return f"Payment ({amount}) exceeds outstanding ({expense.outstanding})."
    payment = ExpensePayment(expense_id=expense.id, amount=amount, payment_date=payment_date, payment_method=method, reference=reference, bank_account_id=bank_id)
    db.session.add(payment)
    db.session.flush()
    calculate_expense_totals(expense)
    try:
        create_payment_journal(expense, payment)
        uid = current_user.id if current_user.is_authenticated else None
        log_audit("payment_recorded", "expense", expense.id, uid, expense.company_id)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return f"Payment error: {str(e)}"
    return None


def create_approval_journal(expense):
    cid = expense.company_id
    exp_acct = expense.account or get_or_create_account(cid, "Expense", "General Expenses")
    pay_acct = get_or_create_account(cid, "Liability", "Accounts Payable")
    entry = JournalEntry(entry_date=expense.bill_date, description=f"Expense #{expense.id} approved", reference_type="expense_approval", reference_id=expense.id, company_id=cid)
    db.session.add(entry)
    db.session.flush()
    db.session.add(JournalLine(entry_id=entry.id, account_id=exp_acct.id, debit=expense.subtotal, credit=0.0, description="Expense amount"))
    if expense.tax_amount and expense.tax_amount > 0:
        gst_acct = get_or_create_account(cid, "Asset", "Input GST")
        db.session.add(JournalLine(entry_id=entry.id, account_id=gst_acct.id, debit=expense.tax_amount, credit=0.0, description="Input GST"))
    db.session.add(JournalLine(entry_id=entry.id, account_id=pay_acct.id, debit=0.0, credit=expense.total_amount, description="Accounts Payable"))
    total_debit = expense.subtotal + (expense.tax_amount or 0.0)
    if abs(total_debit - expense.total_amount) > 0.01:
        raise ValueError(f"Journal imbalance: debit={total_debit}, credit={expense.total_amount}")


def create_payment_journal(expense, payment):
    cid = expense.company_id
    pay_acct = get_or_create_account(cid, "Liability", "Accounts Payable")
    bank_acct = db.session.get(Account, payment.bank_account_id) if payment.bank_account_id else None
    if not bank_acct:
        bank_acct = get_or_create_account(cid, "Asset", "Bank Account")
    entry = JournalEntry(entry_date=payment.payment_date, description=f"Payment for Expense #{expense.id}", reference_type="expense_payment", reference_id=payment.id, company_id=cid)
    db.session.add(entry)
    db.session.flush()
    db.session.add(JournalLine(entry_id=entry.id, account_id=pay_acct.id, debit=payment.amount, credit=0.0, description="Payment against payable"))
    db.session.add(JournalLine(entry_id=entry.id, account_id=bank_acct.id, debit=0.0, credit=payment.amount, description="Bank payment"))


def log_audit(action, entity_type, entity_id, user_id, company_id, details=None):
    db.session.add(AuditLog(action=action, entity_type=entity_type, entity_id=entity_id, user_id=user_id, company_id=company_id, details=details))


# -----------------------------------------------------------------------------
# Routes
# -----------------------------------------------------------------------------
@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    projects = Project.query.order_by(Project.created_at.desc()).limit(6).all()
    return render_template("index.html", projects=projects)


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    error = None
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm_password") or ""
        if not email:
            error = "Email is required."
        elif not password:
            error = "Password is required."
        elif password != confirm:
            error = "Passwords do not match."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif User.query.filter_by(email=email).first():
            error = "That email is already registered."
        else:
            user = User(email=email)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            login_user(user)
            return redirect(url_for("dashboard"))
    return render_template("register.html", error=error)


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    error = None
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            error = "Invalid email or password."
        else:
            login_user(user)
            next_url = request.args.get("next") or url_for("dashboard")
            return redirect(next_url)
    return render_template("login.html", error=error)


@app.route("/logout", methods=["GET", "POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html")


# -----------------------------------------------------------------------------
# Daily site reports (Phase 2)
# -----------------------------------------------------------------------------
@app.route("/reports")
@login_required
def report_list():
    reports = DailySiteReport.query.order_by(DailySiteReport.report_date.desc(), DailySiteReport.created_at.desc()).all()
    return render_template("report_list.html", reports=reports)


@app.route("/reports/new", methods=["GET", "POST"])
@login_required
def report_new():
    error = None
    if request.method == "POST":
        report_date_str = request.form.get("report_date") or ""
        site_name = (request.form.get("site_name") or "").strip() or None
        weather = (request.form.get("weather") or "").strip()
        manpower = (request.form.get("manpower") or "").strip()
        progress = (request.form.get("progress") or "").strip()
        incidents = (request.form.get("incidents") or "").strip()
        if not report_date_str:
            error = "Report date is required."
        elif not weather:
            error = "Weather is required."
        elif not manpower:
            error = "Manpower is required."
        elif not progress:
            error = "Progress is required."
        elif not incidents:
            error = "Incidents is required (enter 'None' if none)."
        else:
            try:
                report_date = datetime.strptime(report_date_str, "%Y-%m-%d").date()
            except ValueError:
                error = "Invalid date format."
            if not error:
                report = DailySiteReport(
                    report_date=report_date,
                    site_name=site_name,
                    weather=weather,
                    manpower=manpower,
                    progress=progress,
                    incidents=incidents,
                    user_id=current_user.id,
                )
                db.session.add(report)
                db.session.commit()
                return redirect(url_for("report_detail", id=report.id))
    return render_template("report_form.html", error=error)


@app.route("/reports/<int:id>")
@login_required
def report_detail(id):
    report = DailySiteReport.query.get_or_404(id)
    return render_template("report_detail.html", report=report)


# -----------------------------------------------------------------------------
# Public: Projects (Appaswamy-inspired)
# -----------------------------------------------------------------------------
@app.route("/projects")
def project_list():
    status_filter = request.args.get("status")
    q = Project.query
    if status_filter:
        q = q.filter_by(status=status_filter)
    projects = q.order_by(Project.created_at.desc()).all()
    return render_template("projects.html", projects=projects, status_filter=status_filter)


@app.route("/projects/<slug>", methods=["GET", "POST"])
def project_detail(slug):
    project = Project.query.filter_by(slug=slug).first_or_404()
    enquiry_sent = False
    error = None
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        email = (request.form.get("email") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        budget = (request.form.get("budget") or "").strip()
        message = (request.form.get("message") or "").strip()
        consent = request.form.get("consent") == "on"
        if not name:
            error = "Name is required."
        elif not email:
            error = "Email is required."
        elif not consent:
            error = "Please accept the consent to be contacted."
        else:
            enq = Enquiry(name=name, email=email, phone=phone or None, budget=budget or None, message=message or None, project_id=project.id)
            db.session.add(enq)
            db.session.commit()

            # Send email notification
            send_enquiry_email(name, email, phone, message, project.name)

            enquiry_sent = True
    faqs = project.faqs.order_by(ProjectFAQ.sort_order).all()
    return render_template("project_detail.html", project=project, enquiry_sent=enquiry_sent, error=error, faqs=faqs)


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/uploads/<path:filename>")
def uploads(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


# -----------------------------------------------------------------------------
# Admin UI (upload projects, reports, construction gallery)
# -----------------------------------------------------------------------------
@app.route("/admin")
@login_required
@admin_required
def admin_index():
    return render_template(
        "admin/index.html",
        projects_count=Project.query.count(),
        reports_count=DailySiteReport.query.count(),
        enquiries_count=Enquiry.query.count(),
        gallery_count=ConstructionMedia.query.count(),
    )


@app.route("/admin/projects")
@login_required
@admin_required
def admin_projects():
    projects = Project.query.order_by(Project.name).all()
    return render_template("admin/projects.html", projects=projects)


@app.route("/admin/projects/<int:id>/images", methods=["GET", "POST"])
@login_required
@admin_required
def admin_project_images(id):
    project = Project.query.get_or_404(id)
    if request.method == "POST":
        path = save_upload("projects")
        if path:
            img = ProjectImage(project_id=project.id, filename=path, caption=request.form.get("caption") or None)
            db.session.add(img)
            db.session.commit()
        return redirect(url_for("admin_project_images", id=id))
    images = project.images.order_by(ProjectImage.sort_order).all()
    return render_template("admin/project_images.html", project=project, images=images)


@app.route("/admin/projects/<int:id>/set-cover", methods=["POST"])
@login_required
@admin_required
def admin_project_set_cover(id):
    project = Project.query.get_or_404(id)
    img_id = request.form.get("image_id")
    img = ProjectImage.query.filter_by(project_id=project.id, id=img_id).first()
    if img:
        project.image_url = img.filename
        db.session.commit()
    return redirect(url_for("admin_project_images", id=id))


@app.route("/admin/gallery", methods=["GET", "POST"])
@login_required
@admin_required
def admin_gallery():
    if request.method == "POST":
        path = save_upload("gallery")
        if path:
            m = ConstructionMedia(
                title=request.form.get("title") or None,
                category=request.form.get("category") or "gallery",
                filename=path,
                description=request.form.get("description") or None,
            )
            db.session.add(m)
            db.session.commit()
        return redirect(url_for("admin_gallery"))
    items = ConstructionMedia.query.order_by(ConstructionMedia.created_at.desc()).all()
    return render_template("admin/gallery.html", items=items)


@app.route("/admin/reports")
@login_required
@admin_required
def admin_reports():
    reports = DailySiteReport.query.order_by(DailySiteReport.report_date.desc()).all()
    return render_template("admin/reports.html", reports=reports)


@app.route("/admin/reports/<int:id>/attachments", methods=["GET", "POST"])
@login_required
@admin_required
def admin_report_attachments(id):
    report = DailySiteReport.query.get_or_404(id)
    if request.method == "POST":
        path = save_upload("reports")
        if path:
            att = ReportAttachment(report_id=report.id, filename=path)
            db.session.add(att)
            db.session.commit()
        return redirect(url_for("admin_report_attachments", id=id))
    attachments = report.attachments.all()
    return render_template("admin/report_attachments.html", report=report, attachments=attachments)


@app.route("/contact", methods=["GET", "POST"])
def contact():
    contact_sent = False
    error = None
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        email = (request.form.get("email") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        message = (request.form.get("message") or "").strip()
        if not name:
            error = "Name is required."
        elif not email:
            error = "Email is required."
        else:
            enq = Enquiry(name=name, email=email, phone=phone or None, message=message or None, project_id=None)
            db.session.add(enq)
            db.session.commit()

            # Send email notification
            send_enquiry_email(name, email, phone, message)

            contact_sent = True
    return render_template("contact.html", contact_sent=contact_sent, error=error)


# -----------------------------------------------------------------------------
# Vendors
# -----------------------------------------------------------------------------
@app.route("/vendors")
@login_required
def vendor_list():
    company = get_default_company()
    vendors = Vendor.query.filter_by(company_id=company.id).order_by(Vendor.name).all()
    return render_template("vendors.html", vendors=vendors)


@app.route("/vendors/new", methods=["GET", "POST"])
@login_required
def vendor_new():
    error = None
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        if not name:
            error = "Vendor name is required."
        else:
            company = get_default_company()
            v = Vendor(name=name, email=(request.form.get("email") or "").strip() or None, phone=(request.form.get("phone") or "").strip() or None, address=(request.form.get("address") or "").strip() or None, gstin=(request.form.get("gstin") or "").strip() or None, company_id=company.id)
            db.session.add(v)
            db.session.commit()
            log_audit("created", "vendor", v.id, current_user.id, company.id)
            return redirect(url_for("vendor_list"))
    return render_template("vendor_form.html", error=error, vendor=None)


@app.route("/vendors/<int:id>/edit", methods=["GET", "POST"])
@login_required
def vendor_edit(id):
    vendor = Vendor.query.get_or_404(id)
    error = None
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        if not name:
            error = "Vendor name is required."
        else:
            vendor.name = name
            vendor.email = (request.form.get("email") or "").strip() or None
            vendor.phone = (request.form.get("phone") or "").strip() or None
            vendor.address = (request.form.get("address") or "").strip() or None
            vendor.gstin = (request.form.get("gstin") or "").strip() or None
            db.session.commit()
            return redirect(url_for("vendor_list"))
    return render_template("vendor_form.html", error=error, vendor=vendor)


# -----------------------------------------------------------------------------
# Expenses
# -----------------------------------------------------------------------------
@app.route("/expenses")
@login_required
def expense_list():
    company = get_default_company()
    status_filter = request.args.get("status")
    search = request.args.get("search", "").strip()
    page = request.args.get("page", 1, type=int)
    per_page = 20
    q = Expense.query.filter_by(company_id=company.id)
    if status_filter:
        q = q.filter_by(status=status_filter)
    if search:
        q = q.filter(Expense.bill_number.ilike(f"%{search}%"))
    sort = request.args.get("sort", "date_desc")
    if sort == "date_asc":
        q = q.order_by(Expense.bill_date.asc())
    elif sort == "amount_desc":
        q = q.order_by(Expense.total_amount.desc())
    elif sort == "amount_asc":
        q = q.order_by(Expense.total_amount.asc())
    else:
        q = q.order_by(Expense.bill_date.desc())
    total = q.count()
    total_pages = max(1, (total + per_page - 1) // per_page)
    expenses = q.offset((page - 1) * per_page).limit(per_page).all()
    return render_template("expenses.html", expenses=expenses, status_filter=status_filter, search=search, page=page, total_pages=total_pages)


@app.route("/expenses/new", methods=["GET", "POST"])
@login_required
def expense_new():
    company = get_default_company()
    error = None
    if request.method == "POST":
        bill_date_str = request.form.get("bill_date") or ""
        if not bill_date_str:
            error = "Bill date is required."
        else:
            try:
                bill_date = datetime.strptime(bill_date_str, "%Y-%m-%d").date()
            except ValueError:
                error = "Invalid date format."
            if not error:
                due_str = request.form.get("due_date") or ""
                due_date = None
                if due_str:
                    try:
                        due_date = datetime.strptime(due_str, "%Y-%m-%d").date()
                    except ValueError:
                        pass
                vendor_id = request.form.get("vendor_id", type=int) or None
                tax_rate_id = request.form.get("tax_rate_id", type=int) or None
                exp = Expense(bill_number=(request.form.get("bill_number") or "").strip() or None, bill_date=bill_date, due_date=due_date, notes=(request.form.get("notes") or "").strip() or None, company_id=company.id, vendor_id=vendor_id, tax_rate_id=tax_rate_id, created_by=current_user.id)
                db.session.add(exp)
                log_audit("created", "expense", exp.id, current_user.id, company.id)
                return redirect(url_for("expense_detail", id=exp.id))
    vendors = Vendor.query.filter_by(company_id=company.id, is_active=True).order_by(Vendor.name).all()
    tax_rates = TaxRate.query.filter_by(company_id=company.id).all()
    return render_template("expense_form.html", error=error, vendors=vendors, tax_rates=tax_rates)


@app.route("/expenses/<int:id>")
@login_required
def expense_detail(id):
    expense = Expense.query.get_or_404(id)
    items = expense.items.all()
    payments = expense.payments.order_by(ExpensePayment.payment_date.desc()).all()
    journals = JournalEntry.query.filter_by(reference_type="expense_approval", reference_id=expense.id).all()
    journals += JournalEntry.query.filter(
        JournalEntry.reference_type == "expense_payment",
        JournalEntry.reference_id.in_([p.id for p in payments])
    ).all() if payments else []
    return render_template("expense_detail.html", expense=expense, items=items, payments=payments, journals=journals)


@app.route("/expenses/<int:id>/add-item", methods=["POST"])
@login_required
def expense_add_item(id):
    expense = Expense.query.get_or_404(id)
    if expense.status != ExpenseStatus.DRAFT.value:
        return redirect(url_for("expense_detail", id=id))
    desc = (request.form.get("description") or "").strip()
    qty = request.form.get("quantity", 1, type=float)
    price = request.form.get("unit_price", 0, type=float)
    if desc:
        item = ExpenseItem(expense_id=expense.id, description=desc, quantity=qty, unit_price=price, amount=round(qty * price, 2))
        db.session.add(item)
        calculate_expense_totals(expense)
        db.session.commit()
    return redirect(url_for("expense_detail", id=id))


@app.route("/expenses/<int:id>/delete-item/<int:item_id>", methods=["POST"])
@login_required
def expense_delete_item(id, item_id):
    expense = Expense.query.get_or_404(id)
    if expense.status != ExpenseStatus.DRAFT.value:
        return redirect(url_for("expense_detail", id=id))
    item = ExpenseItem.query.get_or_404(item_id)
    if item.expense_id == expense.id:
        db.session.delete(item)
        calculate_expense_totals(expense)
        db.session.commit()
    return redirect(url_for("expense_detail", id=id))


@app.route("/expenses/<int:id>/approve", methods=["POST"])
@login_required
def expense_approve(id):
    expense = Expense.query.get_or_404(id)
    error = approve_expense_action(expense, current_user.id)
    if error:
        items = expense.items.all()
        payments = expense.payments.all()
        return render_template("expense_detail.html", expense=expense, items=items, payments=payments, journals=[], approve_error=error)
    return redirect(url_for("expense_detail", id=id))


@app.route("/expenses/<int:id>/payment", methods=["POST"])
@login_required
def expense_payment(id):
    expense = Expense.query.get_or_404(id)
    amount = request.form.get("amount", 0, type=float)
    pdate_str = request.form.get("payment_date") or ""
    method = (request.form.get("payment_method") or "").strip() or None
    ref = (request.form.get("reference") or "").strip() or None
    try:
        pdate = datetime.strptime(pdate_str, "%Y-%m-%d").date()
    except ValueError:
        pdate = date.today()
    error = record_payment_action(expense, amount, pdate, method, ref)
    if error:
        items = expense.items.all()
        payments = expense.payments.all()
        return render_template("expense_detail.html", expense=expense, items=items, payments=payments, journals=[], payment_error=error)
    return redirect(url_for("expense_detail", id=id))


@app.route("/expenses/<int:id>/upload-receipt", methods=["POST"])
@login_required
def expense_upload_receipt(id):
    expense = Expense.query.get_or_404(id)
    path = save_upload("receipts")
    if path:
        expense.receipt_file = path
        db.session.commit()
    return redirect(url_for("expense_detail", id=id))


# -----------------------------------------------------------------------------
# Init DB (create tables if missing) + seed sample project
# -----------------------------------------------------------------------------
def seed_admin_user():
    if User.query.filter_by(is_admin=True).first():
        return
    admin = User(email="admin@prevertex.com", is_admin=True)
    admin.set_password("admin123")
    db.session.add(admin)
    db.session.commit()


def seed_sample_project():
    if Project.query.first():
        return
    p = Project(
        name="Prevertex Towers",
        slug="prevertex-towers",
        location="Chennai",
        status="Ongoing",
        short_description="A modern residential project by Prevertex. Quality construction with premium amenities.",
        description="Prevertex Towers offers 3 & 4 BHK apartments with contemporary design and a host of amenities. Located for easy connectivity.",
        rera_no="TN/29/Building/0527/2024",
        apartment_types="3 & 4 BHK",
        features_text="Rainwater Harvesting\nWater Treatment Plant\nSwimming Pool\nClubhouse\nFitness Centre\nCCTV Surveillance\nLandscaped Garden\nPower Backup\nLifts with ARD",
        specifications_text="Flooring: Italian marble (living, bedrooms), anti-skid (balcony, bathrooms).\nDoors: Solid wooden main door, veneer bedroom doors.\nElectrical: 3-phase, modular switches, home automation provision.",
    )
    db.session.add(p)
    db.session.flush()
    for i, (q, a) in enumerate([
        ("Where is the project located?", "Prevertex Towers is located in Chennai with good connectivity to key areas."),
        ("What are the configurations?", "3BHK and 4BHK apartments are available."),
        ("Is the project RERA approved?", "Yes. RERA No. TN/29/Building/0527/2024."),
    ]):
        db.session.add(ProjectFAQ(project_id=p.id, question=q, answer=a, sort_order=i))
    db.session.commit()


def seed_default_company():
    if Company.query.first():
        return
    c = Company(name="Prevertex Projects")
    db.session.add(c)
    db.session.flush()
    for atype, aname in [("Expense", "General Expenses"), ("Liability", "Accounts Payable"), ("Asset", "Bank Account"), ("Asset", "Input GST")]:
        db.session.add(Account(name=aname, account_type=atype, company_id=c.id, is_default=True))
    for tname, trate in [("GST 5%", 5.0), ("GST 12%", 12.0), ("GST 18%", 18.0), ("GST 28%", 28.0)]:
        db.session.add(TaxRate(name=tname, rate=trate, company_id=c.id))
    db.session.commit()


with app.app_context():
    db.create_all()
    seed_admin_user()
    seed_sample_project()
    seed_default_company()
