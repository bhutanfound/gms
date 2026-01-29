from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)

BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "grant.db"
UPLOAD_DIR = BASE_DIR / "uploads"

UPLOAD_DIR.mkdir(exist_ok=True)

app = Flask(__name__)
app.config["SECRET_KEY"] = "bf-grant-management-dev"


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exception: Exception | None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    db = get_db()
    db.executescript(
        """
        create table if not exists users (
            id integer primary key autoincrement,
            username text unique not null,
            full_name text not null,
            role text not null,
            program_id integer,
            created_at text not null
        );

        create table if not exists programs (
            id integer primary key autoincrement,
            name text not null,
            description text,
            created_at text not null
        );

        create table if not exists opportunities (
            id integer primary key autoincrement,
            program_id integer not null,
            name text not null,
            status text not null,
            publish_start text,
            publish_end text,
            eligibility_summary text,
            form_version text,
            created_at text not null,
            foreign key(program_id) references programs(id)
        );

        create table if not exists applications (
            id integer primary key autoincrement,
            opportunity_id integer not null,
            applicant_id integer not null,
            project_title text,
            summary text,
            budget_total real,
            status text not null,
            submitted_at text,
            withdrawn_at text,
            created_at text not null,
            foreign key(opportunity_id) references opportunities(id),
            foreign key(applicant_id) references users(id)
        );

        create table if not exists review_assignments (
            id integer primary key autoincrement,
            application_id integer not null,
            reviewer_id integer not null,
            status text not null,
            recused_at text,
            assigned_at text not null,
            foreign key(application_id) references applications(id),
            foreign key(reviewer_id) references users(id)
        );

        create table if not exists reviews (
            id integer primary key autoincrement,
            application_id integer not null,
            reviewer_id integer not null,
            rubric_version text,
            total_score integer,
            notes text,
            created_at text not null,
            foreign key(application_id) references applications(id),
            foreign key(reviewer_id) references users(id)
        );

        create table if not exists decisions (
            id integer primary key autoincrement,
            application_id integer not null,
            decision text not null,
            decided_by integer not null,
            rationale text,
            decided_at text not null,
            foreign key(application_id) references applications(id),
            foreign key(decided_by) references users(id)
        );

        create table if not exists awards (
            id integer primary key autoincrement,
            application_id integer not null,
            status text not null,
            start_date text,
            end_date text,
            total_amount real,
            created_at text not null,
            foreign key(application_id) references applications(id)
        );

        create table if not exists agreements (
            id integer primary key autoincrement,
            award_id integer not null,
            status text not null,
            template_name text,
            sent_at text,
            signed_at text,
            countersigned_at text,
            created_at text not null,
            foreign key(award_id) references awards(id)
        );

        create table if not exists award_conditions (
            id integer primary key autoincrement,
            award_id integer not null,
            status text not null,
            description text not null,
            cleared_at text,
            created_at text not null,
            foreign key(award_id) references awards(id)
        );

        create table if not exists tranches (
            id integer primary key autoincrement,
            award_id integer not null,
            name text not null,
            due_date text,
            amount real,
            status text not null,
            created_at text not null,
            foreign key(award_id) references awards(id)
        );

        create table if not exists disbursements (
            id integer primary key autoincrement,
            tranche_id integer not null,
            requested_by integer not null,
            status text not null,
            approved_at text,
            paid_at text,
            created_at text not null,
            foreign key(tranche_id) references tranches(id),
            foreign key(requested_by) references users(id)
        );

        create table if not exists reports (
            id integer primary key autoincrement,
            award_id integer not null,
            title text not null,
            status text not null,
            due_at text,
            submitted_at text,
            reviewed_at text,
            created_at text not null,
            foreign key(award_id) references awards(id)
        );

        create table if not exists documents (
            id integer primary key autoincrement,
            owner_type text not null,
            owner_id integer not null,
            filename text not null,
            stored_filename text not null,
            mime_type text,
            virus_scan_status text not null,
            uploaded_at text not null
        );

        create table if not exists audit_events (
            id integer primary key autoincrement,
            actor_id integer,
            action text not null,
            entity_type text not null,
            entity_id integer not null,
            occurred_at text not null,
            payload text
        );
        """
    )
    db.commit()


def seed_data() -> None:
    db = get_db()
    existing = db.execute("select count(*) as count from users").fetchone()["count"]
    if existing:
        return
    now = datetime.utcnow().isoformat()
    db.execute(
        "insert into programs (name, description, created_at) values (?, ?, ?)",
        ("Bhutan Foundation Grants", "Primary program portfolio", now),
    )
    program_id = db.execute("select id from programs").fetchone()["id"]
    users = [
        ("admin", "Global Admin", "global_admin", None),
        ("program_admin", "Program Admin", "program_admin", program_id),
        ("reviewer", "Reviewer", "reviewer", program_id),
        ("applicant", "Applicant User", "applicant", None),
        ("finance", "Finance Officer", "finance", program_id),
    ]
    for username, name, role, program_id in users:
        db.execute(
            """
            insert into users (username, full_name, role, program_id, created_at)
            values (?, ?, ?, ?, ?)
            """,
            (username, name, role, program_id, now),
        )
    db.commit()


def current_user() -> sqlite3.Row | None:
    user_id = session.get("user_id")
    if not user_id:
        return None
    return get_db().execute("select * from users where id = ?", (user_id,)).fetchone()


def require_login(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapper


def require_roles(*roles):
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect(url_for("login"))
            if user["role"] not in roles:
                flash("You do not have access to that page.", "error")
                return redirect(url_for("dashboard"))
            return view(*args, **kwargs)

        return wrapper

    return decorator


def log_event(actor_id: int | None, action: str, entity_type: str, entity_id: int, payload: str = "") -> None:
    db = get_db()
    db.execute(
        """
        insert into audit_events (actor_id, action, entity_type, entity_id, occurred_at, payload)
        values (?, ?, ?, ?, ?, ?)
        """,
        (actor_id, action, entity_type, entity_id, datetime.utcnow().isoformat(), payload),
    )
    db.commit()


@app.before_request
def setup() -> None:
    init_db()
    seed_data()


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        user = get_db().execute("select * from users where username = ?", (username,)).fetchone()
        if user:
            session["user_id"] = user["id"]
            flash(f"Welcome, {user['full_name']}!", "success")
            return redirect(url_for("dashboard"))
        flash("Unknown username.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@require_login
def dashboard():
    user = current_user()
    db = get_db()
    programs = db.execute("select * from programs").fetchall()
    opportunities = db.execute("select * from opportunities").fetchall()
    applications = db.execute(
        """
        select applications.*, opportunities.name as opportunity_name
        from applications
        join opportunities on opportunities.id = applications.opportunity_id
        order by applications.created_at desc
        limit 5
        """
    ).fetchall()
    return render_template(
        "index.html",
        user=user,
        programs=programs,
        opportunities=opportunities,
        applications=applications,
    )


@app.route("/programs", methods=["GET", "POST"])
@require_roles("global_admin", "program_admin")
def programs():
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        if name:
            db.execute(
                "insert into programs (name, description, created_at) values (?, ?, ?)",
                (name, description, datetime.utcnow().isoformat()),
            )
            db.commit()
            flash("Program created.", "success")
        return redirect(url_for("programs"))
    programs = db.execute("select * from programs").fetchall()
    return render_template("programs.html", programs=programs)


@app.route("/programs/<int:program_id>")
@require_login
def program_detail(program_id: int):
    db = get_db()
    program = db.execute("select * from programs where id = ?", (program_id,)).fetchone()
    opportunities = db.execute(
        "select * from opportunities where program_id = ? order by created_at desc",
        (program_id,),
    ).fetchall()
    return render_template("program_detail.html", program=program, opportunities=opportunities)


@app.route("/programs/<int:program_id>/opportunities", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager")
def create_opportunity(program_id: int):
    db = get_db()
    name = request.form.get("name", "").strip()
    eligibility = request.form.get("eligibility_summary", "").strip()
    publish_start = request.form.get("publish_start", "").strip()
    publish_end = request.form.get("publish_end", "").strip()
    if name:
        db.execute(
            """
            insert into opportunities
            (program_id, name, status, publish_start, publish_end, eligibility_summary, form_version, created_at)
            values (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                program_id,
                name,
                "draft",
                publish_start,
                publish_end,
                eligibility,
                "v1",
                datetime.utcnow().isoformat(),
            ),
        )
        db.commit()
        flash("Opportunity created.", "success")
    return redirect(url_for("program_detail", program_id=program_id))


@app.route("/opportunities/<int:opportunity_id>")
@require_login
def opportunity_detail(opportunity_id: int):
    db = get_db()
    opportunity = db.execute("select * from opportunities where id = ?", (opportunity_id,)).fetchone()
    applications = db.execute(
        """
        select applications.*, users.full_name as applicant_name
        from applications
        join users on users.id = applications.applicant_id
        where applications.opportunity_id = ?
        order by applications.created_at desc
        """,
        (opportunity_id,),
    ).fetchall()
    return render_template("opportunity_detail.html", opportunity=opportunity, applications=applications)


@app.route("/opportunities/<int:opportunity_id>/publish", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager")
def publish_opportunity(opportunity_id: int):
    db = get_db()
    db.execute("update opportunities set status = ? where id = ?", ("published", opportunity_id))
    db.commit()
    log_event(session.get("user_id"), "opportunity.published", "opportunity", opportunity_id)
    flash("Opportunity published.", "success")
    return redirect(url_for("opportunity_detail", opportunity_id=opportunity_id))


@app.route("/opportunities/<int:opportunity_id>/apply", methods=["GET", "POST"])
@require_roles("applicant")
def apply(opportunity_id: int):
    db = get_db()
    opportunity = db.execute("select * from opportunities where id = ?", (opportunity_id,)).fetchone()
    if request.method == "POST":
        title = request.form.get("project_title", "").strip()
        summary = request.form.get("summary", "").strip()
        budget_total = request.form.get("budget_total", "").strip() or None
        db.execute(
            """
            insert into applications
            (opportunity_id, applicant_id, project_title, summary, budget_total, status, created_at)
            values (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                opportunity_id,
                session["user_id"],
                title,
                summary,
                budget_total,
                "draft",
                datetime.utcnow().isoformat(),
            ),
        )
        db.commit()
        application_id = db.execute("select last_insert_rowid() as id").fetchone()["id"]
        log_event(session.get("user_id"), "application.created", "application", application_id)
        flash("Application draft created.", "success")
        return redirect(url_for("application_detail", application_id=application_id))
    return render_template("apply.html", opportunity=opportunity)


@app.route("/applications/<int:application_id>")
@require_login
def application_detail(application_id: int):
    db = get_db()
    application = db.execute(
        """
        select applications.*, opportunities.name as opportunity_name, users.full_name as applicant_name
        from applications
        join opportunities on opportunities.id = applications.opportunity_id
        join users on users.id = applications.applicant_id
        where applications.id = ?
        """,
        (application_id,),
    ).fetchone()
    assignments = db.execute(
        """
        select review_assignments.*, users.full_name as reviewer_name
        from review_assignments
        join users on users.id = review_assignments.reviewer_id
        where review_assignments.application_id = ?
        """,
        (application_id,),
    ).fetchall()
    reviews = db.execute(
        """
        select reviews.*, users.full_name as reviewer_name
        from reviews
        join users on users.id = reviews.reviewer_id
        where reviews.application_id = ?
        """,
        (application_id,),
    ).fetchall()
    decision = db.execute(
        """
        select decisions.*, users.full_name as decided_by_name
        from decisions
        join users on users.id = decisions.decided_by
        where decisions.application_id = ?
        """,
        (application_id,),
    ).fetchone()
    documents = db.execute(
        "select * from documents where owner_type = ? and owner_id = ?",
        ("application", application_id),
    ).fetchall()
    return render_template(
        "application_detail.html",
        application=application,
        assignments=assignments,
        reviews=reviews,
        decision=decision,
        documents=documents,
    )


@app.route("/applications/<int:application_id>/submit", methods=["POST"])
@require_roles("applicant")
def submit_application(application_id: int):
    db = get_db()
    db.execute(
        "update applications set status = ?, submitted_at = ? where id = ?",
        ("submitted", datetime.utcnow().isoformat(), application_id),
    )
    db.commit()
    log_event(session.get("user_id"), "application.submitted", "application", application_id)
    flash("Application submitted.", "success")
    return redirect(url_for("application_detail", application_id=application_id))


@app.route("/applications/<int:application_id>/assign", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager")
def assign_reviewer(application_id: int):
    reviewer_id = request.form.get("reviewer_id")
    db = get_db()
    if reviewer_id:
        db.execute(
            """
            insert into review_assignments
            (application_id, reviewer_id, status, assigned_at)
            values (?, ?, ?, ?)
            """,
            (application_id, reviewer_id, "assigned", datetime.utcnow().isoformat()),
        )
        db.commit()
        log_event(session.get("user_id"), "review.assigned", "application", application_id)
        flash("Reviewer assigned.", "success")
    return redirect(url_for("application_detail", application_id=application_id))


@app.route("/applications/<int:application_id>/review", methods=["POST"])
@require_roles("reviewer")
def submit_review(application_id: int):
    score = request.form.get("total_score", "").strip()
    notes = request.form.get("notes", "").strip()
    db = get_db()
    db.execute(
        """
        insert into reviews (application_id, reviewer_id, rubric_version, total_score, notes, created_at)
        values (?, ?, ?, ?, ?, ?)
        """,
        (
            application_id,
            session["user_id"],
            "v1",
            score or None,
            notes,
            datetime.utcnow().isoformat(),
        ),
    )
    db.commit()
    log_event(session.get("user_id"), "review.submitted", "application", application_id)
    flash("Review submitted.", "success")
    return redirect(url_for("application_detail", application_id=application_id))


@app.route("/applications/<int:application_id>/decision", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager")
def capture_decision(application_id: int):
    decision = request.form.get("decision")
    rationale = request.form.get("rationale", "")
    db = get_db()
    db.execute(
        """
        insert into decisions (application_id, decision, decided_by, rationale, decided_at)
        values (?, ?, ?, ?, ?)
        """,
        (
            application_id,
            decision,
            session["user_id"],
            rationale,
            datetime.utcnow().isoformat(),
        ),
    )
    new_status = "approved" if decision == "approved" else "declined"
    db.execute("update applications set status = ? where id = ?", (new_status, application_id))
    db.commit()
    log_event(session.get("user_id"), f"application.{new_status}", "application", application_id)
    flash("Decision captured.", "success")
    return redirect(url_for("application_detail", application_id=application_id))


@app.route("/applications/<int:application_id>/award", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager")
def create_award(application_id: int):
    total_amount = request.form.get("total_amount", "").strip() or None
    db = get_db()
    db.execute(
        """
        insert into awards (application_id, status, start_date, end_date, total_amount, created_at)
        values (?, ?, ?, ?, ?, ?)
        """,
        (
            application_id,
            "drafting",
            request.form.get("start_date"),
            request.form.get("end_date"),
            total_amount,
            datetime.utcnow().isoformat(),
        ),
    )
    db.commit()
    award_id = db.execute("select last_insert_rowid() as id").fetchone()["id"]
    log_event(session.get("user_id"), "award.created", "award", award_id)
    flash("Award created.", "success")
    return redirect(url_for("award_detail", award_id=award_id))


@app.route("/awards/<int:award_id>")
@require_login
def award_detail(award_id: int):
    db = get_db()
    award = db.execute(
        """
        select awards.*, applications.project_title, applications.id as application_id
        from awards
        join applications on applications.id = awards.application_id
        where awards.id = ?
        """,
        (award_id,),
    ).fetchone()
    agreements = db.execute("select * from agreements where award_id = ?", (award_id,)).fetchall()
    conditions = db.execute("select * from award_conditions where award_id = ?", (award_id,)).fetchall()
    tranches = db.execute("select * from tranches where award_id = ?", (award_id,)).fetchall()
    reports = db.execute("select * from reports where award_id = ?", (award_id,)).fetchall()
    return render_template(
        "award_detail.html",
        award=award,
        agreements=agreements,
        conditions=conditions,
        tranches=tranches,
        reports=reports,
    )


@app.route("/awards/<int:award_id>/status", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager")
def update_award_status(award_id: int):
    status = request.form.get("status")
    db = get_db()
    db.execute("update awards set status = ? where id = ?", (status, award_id))
    db.commit()
    log_event(session.get("user_id"), "award.status_changed", "award", award_id, status)
    flash("Award status updated.", "success")
    return redirect(url_for("award_detail", award_id=award_id))


@app.route("/awards/<int:award_id>/agreements", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager")
def create_agreement(award_id: int):
    template_name = request.form.get("template_name", "").strip()
    db = get_db()
    db.execute(
        """
        insert into agreements (award_id, status, template_name, created_at)
        values (?, ?, ?, ?)
        """,
        (award_id, "draft", template_name, datetime.utcnow().isoformat()),
    )
    db.commit()
    agreement_id = db.execute("select last_insert_rowid() as id").fetchone()["id"]
    log_event(session.get("user_id"), "agreement.created", "agreement", agreement_id)
    flash("Agreement created.", "success")
    return redirect(url_for("award_detail", award_id=award_id))


@app.route("/agreements/<int:agreement_id>/status", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager")
def update_agreement_status(agreement_id: int):
    status = request.form.get("status")
    db = get_db()
    db.execute(
        """
        update agreements
        set status = ?,
            sent_at = case when ? = 'sent' then ? else sent_at end,
            signed_at = case when ? = 'signed' then ? else signed_at end,
            countersigned_at = case when ? = 'countersigned' then ? else countersigned_at end
        where id = ?
        """,
        (
            status,
            status,
            datetime.utcnow().isoformat(),
            status,
            datetime.utcnow().isoformat(),
            status,
            datetime.utcnow().isoformat(),
            agreement_id,
        ),
    )
    db.commit()
    log_event(session.get("user_id"), "agreement.status_changed", "agreement", agreement_id, status)
    flash("Agreement status updated.", "success")
    return redirect(url_for("award_detail", award_id=db.execute("select award_id from agreements where id = ?", (agreement_id,)).fetchone()["award_id"]))


@app.route("/awards/<int:award_id>/conditions", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager")
def add_condition(award_id: int):
    description = request.form.get("description", "").strip()
    if description:
        db = get_db()
        db.execute(
            """
            insert into award_conditions (award_id, status, description, created_at)
            values (?, ?, ?, ?)
            """,
            (award_id, "open", description, datetime.utcnow().isoformat()),
        )
        db.commit()
        condition_id = db.execute("select last_insert_rowid() as id").fetchone()["id"]
        log_event(session.get("user_id"), "condition.created", "condition", condition_id)
        flash("Condition added.", "success")
    return redirect(url_for("award_detail", award_id=award_id))


@app.route("/conditions/<int:condition_id>/clear", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager")
def clear_condition(condition_id: int):
    db = get_db()
    db.execute(
        "update award_conditions set status = ?, cleared_at = ? where id = ?",
        ("cleared", datetime.utcnow().isoformat(), condition_id),
    )
    db.commit()
    log_event(session.get("user_id"), "condition.cleared", "condition", condition_id)
    award_id = db.execute("select award_id from award_conditions where id = ?", (condition_id,)).fetchone()[
        "award_id"
    ]
    return redirect(url_for("award_detail", award_id=award_id))


@app.route("/awards/<int:award_id>/tranches", methods=["POST"])
@require_roles("global_admin", "program_admin", "finance")
def add_tranche(award_id: int):
    name = request.form.get("name", "").strip()
    amount = request.form.get("amount", "").strip() or None
    due_date = request.form.get("due_date", "").strip()
    if name:
        db = get_db()
        db.execute(
            """
            insert into tranches (award_id, name, due_date, amount, status, created_at)
            values (?, ?, ?, ?, ?, ?)
            """,
            (award_id, name, due_date, amount, "requested", datetime.utcnow().isoformat()),
        )
        db.commit()
        tranche_id = db.execute("select last_insert_rowid() as id").fetchone()["id"]
        log_event(session.get("user_id"), "tranche.created", "tranche", tranche_id)
        flash("Tranche added.", "success")
    return redirect(url_for("award_detail", award_id=award_id))


@app.route("/tranches/<int:tranche_id>/disburse", methods=["POST"])
@require_roles("global_admin", "program_admin", "finance")
def disburse(tranche_id: int):
    db = get_db()
    db.execute(
        """
        insert into disbursements (tranche_id, requested_by, status, created_at)
        values (?, ?, ?, ?)
        """,
        (tranche_id, session["user_id"], "requested", datetime.utcnow().isoformat()),
    )
    db.commit()
    disbursement_id = db.execute("select last_insert_rowid() as id").fetchone()["id"]
    log_event(session.get("user_id"), "disbursement.requested", "disbursement", disbursement_id)
    tranche = db.execute("select award_id from tranches where id = ?", (tranche_id,)).fetchone()
    flash("Disbursement requested.", "success")
    return redirect(url_for("award_detail", award_id=tranche["award_id"]))


@app.route("/disbursements/<int:disbursement_id>/status", methods=["POST"])
@require_roles("global_admin", "program_admin", "finance")
def update_disbursement(disbursement_id: int):
    status = request.form.get("status")
    db = get_db()
    db.execute(
        """
        update disbursements
        set status = ?,
            approved_at = case when ? = 'approved' then ? else approved_at end,
            paid_at = case when ? = 'paid' then ? else paid_at end
        where id = ?
        """,
        (
            status,
            status,
            datetime.utcnow().isoformat(),
            status,
            datetime.utcnow().isoformat(),
            disbursement_id,
        ),
    )
    db.commit()
    log_event(session.get("user_id"), "disbursement.status_changed", "disbursement", disbursement_id, status)
    tranche_id = db.execute("select tranche_id from disbursements where id = ?", (disbursement_id,)).fetchone()[
        "tranche_id"
    ]
    award_id = db.execute("select award_id from tranches where id = ?", (tranche_id,)).fetchone()["award_id"]
    flash("Disbursement updated.", "success")
    return redirect(url_for("award_detail", award_id=award_id))


@app.route("/awards/<int:award_id>/reports", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager", "applicant")
def create_report(award_id: int):
    title = request.form.get("title", "").strip()
    due_at = request.form.get("due_at", "").strip()
    if title:
        db = get_db()
        db.execute(
            """
            insert into reports (award_id, title, status, due_at, created_at)
            values (?, ?, ?, ?, ?)
            """,
            (award_id, title, "draft", due_at, datetime.utcnow().isoformat()),
        )
        db.commit()
        report_id = db.execute("select last_insert_rowid() as id").fetchone()["id"]
        log_event(session.get("user_id"), "report.created", "report", report_id)
        flash("Report scheduled.", "success")
    return redirect(url_for("award_detail", award_id=award_id))


@app.route("/reports/<int:report_id>/submit", methods=["POST"])
@require_roles("applicant")
def submit_report(report_id: int):
    db = get_db()
    db.execute(
        "update reports set status = ?, submitted_at = ? where id = ?",
        ("submitted", datetime.utcnow().isoformat(), report_id),
    )
    db.commit()
    log_event(session.get("user_id"), "report.submitted", "report", report_id)
    award_id = db.execute("select award_id from reports where id = ?", (report_id,)).fetchone()["award_id"]
    flash("Report submitted.", "success")
    return redirect(url_for("award_detail", award_id=award_id))


@app.route("/reports/<int:report_id>/review", methods=["POST"])
@require_roles("global_admin", "program_admin", "opportunity_manager")
def review_report(report_id: int):
    status = request.form.get("status")
    db = get_db()
    db.execute(
        "update reports set status = ?, reviewed_at = ? where id = ?",
        (status, datetime.utcnow().isoformat(), report_id),
    )
    db.commit()
    log_event(session.get("user_id"), "report.reviewed", "report", report_id, status)
    award_id = db.execute("select award_id from reports where id = ?", (report_id,)).fetchone()["award_id"]
    flash("Report review updated.", "success")
    return redirect(url_for("award_detail", award_id=award_id))


@app.route("/applications/<int:application_id>/documents", methods=["POST"])
@require_login
def upload_document(application_id: int):
    upload = request.files.get("document")
    if not upload:
        flash("No file selected.", "error")
        return redirect(url_for("application_detail", application_id=application_id))
    stored_name = f"{uuid.uuid4()}_{upload.filename}"
    destination = UPLOAD_DIR / stored_name
    upload.save(destination)
    db = get_db()
    db.execute(
        """
        insert into documents (owner_type, owner_id, filename, stored_filename, mime_type, virus_scan_status, uploaded_at)
        values (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "application",
            application_id,
            upload.filename,
            stored_name,
            upload.mimetype,
            "clean",
            datetime.utcnow().isoformat(),
        ),
    )
    db.commit()
    doc_id = db.execute("select last_insert_rowid() as id").fetchone()["id"]
    log_event(session.get("user_id"), "document.uploaded", "document", doc_id, upload.filename)
    flash("Document uploaded.", "success")
    return redirect(url_for("application_detail", application_id=application_id))


@app.route("/documents/<int:document_id>")
@require_login
def download_document(document_id: int):
    db = get_db()
    doc = db.execute("select * from documents where id = ?", (document_id,)).fetchone()
    return send_from_directory(UPLOAD_DIR, doc["stored_filename"], as_attachment=True, download_name=doc["filename"])


@app.route("/audit")
@require_roles("global_admin", "program_admin")
def audit_log():
    db = get_db()
    events = db.execute(
        """
        select audit_events.*, users.full_name as actor_name
        from audit_events
        left join users on users.id = audit_events.actor_id
        order by occurred_at desc
        limit 100
        """
    ).fetchall()
    return render_template("audit.html", events=events)


@app.route("/users")
@require_roles("global_admin", "program_admin")
def users():
    db = get_db()
    users = db.execute("select users.*, programs.name as program_name from users left join programs on programs.id = users.program_id").fetchall()
    return render_template("users.html", users=users)


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
