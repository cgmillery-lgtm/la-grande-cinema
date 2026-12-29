import os
import secrets
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta
from functools import wraps
from getpass import getpass
from pathlib import Path

from flask import Flask, abort, flash, g, jsonify, redirect, render_template_string, request, session, url_for
from markupsafe import Markup
from werkzeug.security import check_password_hash, generate_password_hash


app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "local-only-change-this-secret")
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", Path(__file__).with_name("cinema.sqlite3")))

BASE = """
<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} — La Grande Cinéma</title>
<style>
body{font:16px/1.5 system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;color:#17231e;background:#f5f7f4}nav,.card,.box{background:white;padding:1rem;border:1px solid #dce5df;border-radius:10px;margin-bottom:1rem}nav{display:flex;gap:1rem;flex-wrap:wrap}a{color:#176b4a}h1{color:#176b4a}button{background:#176b4a;color:white;border:0;padding:.6rem .9rem;border-radius:6px;cursor:pointer}input{padding:.5rem;margin:.25rem}label{margin-right:.5rem}.taken{color:#999;text-decoration:line-through}.message{padding:.7rem;background:#e8f4ec;border-radius:6px}.error{background:#fbe9e8}.warning{background:#fff3cd}.muted{color:#65736c}table{width:100%;border-collapse:collapse;background:white}td,th{padding:.6rem;border-bottom:1px solid #dce5df;text-align:left}.seat{display:inline-block;padding:.5rem;border:1px solid #dce5df;border-radius:6px;margin:.2rem}.seat input{margin:0}.row{display:flex;gap:1rem;flex-wrap:wrap}.row>*{flex:1;min-width:220px}code{background:#eee;padding:.15rem .3rem}
</style></head><body>
<nav><strong><a href="{{ url_for('home') }}">La Grande Cinéma</a></strong><a href="{{ url_for('home') }}">Séances</a>
{% if username %}<a href="{{ url_for('my_reservations') }}">Mes billets</a>{% if is_admin %}<a href="{{ url_for('admin_home') }}">Administration</a>{% endif %}
<form method="post" action="{{ url_for('logout') }}"><input type="hidden" name="csrf" value="{{ csrf }}"><button>Déconnexion</button></form>
{% else %}<a href="{{ url_for('login') }}">Connexion</a><a href="{{ url_for('register') }}">Créer un compte</a>{% endif %}
<a href="{{ url_for('api_docs') }}">API</a></nav>
{% for category,message in messages %}<p class="message {{ category }}">{{ message }}</p>{% endfor %}
{{ body|safe }}
<p class="muted">La Grande Cinéma · Prototype de réservation</p></body></html>
"""


def get_db():
    # On garde une connexion à la base pendant la page.
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE_PATH, timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    # SQLite crée les tables si elles n'existent pas.
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATABASE_PATH)
    db.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS films (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL, synopsis TEXT NOT NULL DEFAULT '',
            duration INTEGER NOT NULL CHECK(duration > 0)
        );
        CREATE TABLE IF NOT EXISTS rooms (
            id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, capacity INTEGER NOT NULL CHECK(capacity > 0)
        );
        CREATE TABLE IF NOT EXISTS seats (
            id INTEGER PRIMARY KEY, room_id INTEGER NOT NULL REFERENCES rooms(id),
            row_name TEXT NOT NULL, number INTEGER NOT NULL,
            UNIQUE(room_id, row_name, number)
        );
        CREATE TABLE IF NOT EXISTS screenings (
            id INTEGER PRIMARY KEY, film_id INTEGER NOT NULL REFERENCES films(id),
            room_id INTEGER NOT NULL REFERENCES rooms(id), starts_at TEXT NOT NULL,
            price REAL NOT NULL DEFAULT 10, status TEXT NOT NULL DEFAULT 'scheduled'
        );
        CREATE TABLE IF NOT EXISTS reservations (
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
            screening_id INTEGER NOT NULL REFERENCES screenings(id), reference TEXT UNIQUE NOT NULL,
            status TEXT NOT NULL DEFAULT 'confirmed', checked_in INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reserved_seats (
            id INTEGER PRIMARY KEY, reservation_id INTEGER NOT NULL REFERENCES reservations(id),
            screening_id INTEGER NOT NULL REFERENCES screenings(id), seat_id INTEGER NOT NULL REFERENCES seats(id),
            active INTEGER NOT NULL DEFAULT 1
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking_per_seat
        ON reserved_seats(screening_id, seat_id) WHERE active = 1;
    """)
    db.commit()
    db.close()


def seed_demo():
    db = sqlite3.connect(DATABASE_PATH)
    db.execute("INSERT OR IGNORE INTO films(title,synopsis,duration) VALUES(?,?,?)",
               ("Le Voyage des lucioles", "Une aventure familiale sous les étoiles.", 105))
    db.execute("INSERT OR IGNORE INTO films(title,synopsis,duration) VALUES(?,?,?)",
               ("Les Rives du temps", "Un drame au cœur d’une ville en mouvement.", 112))
    db.execute("INSERT OR IGNORE INTO rooms(name,capacity) VALUES(?,?)", ("Salle 1", 20))
    db.execute("INSERT OR IGNORE INTO rooms(name,capacity) VALUES(?,?)", ("Salle 2", 12))
    for room_id, rows, per_row in [(1, "ABCD", 5), (2, "ABC", 4)]:
        for row_name in rows:
            for number in range(1, per_row + 1):
                db.execute("INSERT OR IGNORE INTO seats(room_id,row_name,number) VALUES(?,?,?)",
                           (room_id, row_name, number))
    if db.execute("SELECT COUNT(*) FROM screenings").fetchone()[0] == 0:
        tomorrow = datetime.now().astimezone() + timedelta(days=1)
        slots = [(1, 1, tomorrow.replace(hour=18, minute=30, second=0, microsecond=0)),
                 (2, 2, tomorrow.replace(hour=20, minute=0, second=0, microsecond=0))]
        for film_id, room_id, starts_at in slots:
            db.execute("INSERT INTO screenings(film_id,room_id,starts_at,price) VALUES(?,?,?,?)",
                       (film_id, room_id, starts_at.isoformat(timespec="minutes"), 10.00))
    db.commit()
    db.close()


def csrf_value():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


@app.before_request
def check_csrf():
    # Ce code vérifie que le formulaire vient bien de notre site.
    if request.method == "POST" and not request.is_json:
        token = request.form.get("csrf", "")
        if not session.get("csrf") or not secrets.compare_digest(token, session["csrf"]):
            abort(400, "Formulaire expiré. Rechargez la page et réessayez.")


def page(title, template, **values):
    body = render_template_string(template, csrf=csrf_value(), **values)
    return render_template_string(
        BASE, title=title, body=Markup(body), csrf=csrf_value(),
        username=session.get("username"), is_admin=session.get("is_admin", False),
        messages=__import__("flask").get_flashed_messages(with_categories=True),
    )


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            if request.path.startswith("/api/"):
                return jsonify(error="Connexion requise."), 401
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def date_label(value):
    return datetime.fromisoformat(value).strftime("%d/%m/%Y à %H:%M")


app.jinja_env.filters["date_label"] = date_label


def upcoming_screenings():
    rows = get_db().execute("""
        SELECT s.*, f.title, f.synopsis, f.duration, r.name AS room_name, r.capacity,
          (SELECT COUNT(*) FROM reserved_seats rs WHERE rs.screening_id=s.id AND rs.active=1) AS booked
        FROM screenings s JOIN films f ON f.id=s.film_id JOIN rooms r ON r.id=s.room_id
        WHERE s.status IN ('scheduled','cancelled') ORDER BY s.starts_at
    """).fetchall()
    now = datetime.now().astimezone()
    result = []
    for row in rows:
        if datetime.fromisoformat(row["starts_at"]) >= now:
            result.append({**dict(row), "available": max(0, row["capacity"] - row["booked"])})
    return result


@app.get("/")
def home():
    screenings = upcoming_screenings()
    selected_date = request.args.get("date", "")
    if selected_date:
        screenings = [item for item in screenings if item["starts_at"].startswith(selected_date)]
    return page("Séances", """
      <h1>Films et séances</h1>
      <form method="get"><label>Date <input type="date" name="date" value="{{ selected_date }}"></label><button>Filtrer</button>
      <a href="{{ url_for('home') }}">Effacer</a></form>
      {% for s in screenings %}<article class="card"><p><b>{{ s.title }}</b> · {{ s.room_name }} · {{ s.starts_at|date_label }}</p>
      <p>{{ s.synopsis }}</p>{% if s.status=='cancelled' %}<p class="warning">Séance annulée</p>
      {% elif s.available==0 %}<p class="warning">Séance complète</p>{% else %}<p>{{ s.available }} places disponibles</p>{% endif %}
      <a href="{{ url_for('screening_detail', screening_id=s.id) }}">Voir la séance</a></article>
      {% else %}<p>Aucune séance trouvée.</p>{% endfor %}
    """, screenings=screenings, selected_date=selected_date)


@app.get("/seance/<int:screening_id>")
def screening_detail(screening_id):
    db = get_db()
    screening = db.execute("""
      SELECT s.*, f.title, f.synopsis, r.name AS room_name, r.capacity
      FROM screenings s JOIN films f ON f.id=s.film_id JOIN rooms r ON r.id=s.room_id WHERE s.id=?
    """, (screening_id,)).fetchone()
    if not screening:
        abort(404)
    seats = db.execute("""
      SELECT st.*, EXISTS(SELECT 1 FROM reserved_seats rs WHERE rs.screening_id=? AND rs.seat_id=st.id AND rs.active=1) AS taken
      FROM seats st WHERE st.room_id=? ORDER BY st.row_name,st.number
    """, (screening_id, screening["room_id"])).fetchall()
    booked = db.execute("SELECT COUNT(*) FROM reserved_seats WHERE screening_id=? AND active=1", (screening_id,)).fetchone()[0]
    available = max(0, screening["capacity"] - booked)
    return page("Séance", """
      <h1>{{ s.title }}</h1><p>{{ s.room_name }} · {{ s.starts_at|date_label }} · {{ '%.2f'|format(s.price) }} €</p>
      {% if s.status=='cancelled' %}<p class="warning">Séance annulée.</p>
      {% elif available==0 %}<p class="warning">Séance complète.</p>
      {% else %}<p>{{ available }} places disponibles</p>
        {% if username %}<form method="post" action="{{ url_for('reserve', screening_id=s.id) }}"><input type="hidden" name="csrf" value="{{ csrf }}">
        <p>Choisissez vos places :</p>{% for seat in seats %}<label class="seat {% if seat.taken %}taken{% endif %}">
        <input type="checkbox" name="seat_ids" value="{{ seat.id }}" {% if seat.taken %}disabled{% endif %}>{{ seat.row_name }}{{ seat.number }}</label>{% endfor %}
        <p><button>Confirmer la réservation</button></p></form>
        {% else %}<p><a href="{{ url_for('login') }}">Connectez-vous pour réserver.</a></p>{% endif %}
      {% endif %}
    """, s=screening, seats=seats, available=available)


def make_reservation(user_id, screening_id, seat_ids):
    # On bloque la base le temps de vérifier puis enregistrer les places.
    if not seat_ids or len(set(seat_ids)) != len(seat_ids):
        raise ValueError("Choisissez une ou plusieurs places distinctes.")
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        screening = db.execute(
            "SELECT s.*,r.capacity FROM screenings s JOIN rooms r ON r.id=s.room_id WHERE s.id=?",
            (screening_id,),
        ).fetchone()
        if not screening:
            raise ValueError("Séance introuvable.")
        if screening["status"] != "scheduled" or datetime.fromisoformat(screening["starts_at"]) <= datetime.now().astimezone():
            raise ValueError("Cette séance n’est plus ouverte à la réservation.")
        placeholders = ",".join("?" for _ in seat_ids)
        seats = db.execute(f"SELECT id FROM seats WHERE room_id=? AND id IN ({placeholders})",
                           [screening["room_id"], *seat_ids]).fetchall()
        if len(seats) != len(seat_ids):
            raise ValueError("Une place ne correspond pas à cette salle.")
        booked = db.execute("SELECT COUNT(*) FROM reserved_seats WHERE screening_id=? AND active=1", (screening_id,)).fetchone()[0]
        if booked + len(seats) > screening["capacity"]:
            raise ValueError("Il ne reste pas assez de places.")
        reference = "GC-" + uuid.uuid4().hex[:10].upper()
        cursor = db.execute("INSERT INTO reservations(user_id,screening_id,reference,created_at) VALUES(?,?,?,?)",
                            (user_id, screening_id, reference, datetime.now().astimezone().isoformat(timespec="seconds")))
        for seat in seats:
            db.execute("INSERT INTO reserved_seats(reservation_id,screening_id,seat_id) VALUES(?,?,?)",
                       (cursor.lastrowid, screening_id, seat["id"]))
        db.commit()
        return reference
    except sqlite3.IntegrityError as exc:
        db.rollback()
        raise ValueError("Une place vient d’être réservée. Choisissez-en une autre.") from exc
    except Exception:
        db.rollback()
        raise


@app.post("/seance/<int:screening_id>/reserver")
@login_required
def reserve(screening_id):
    try:
        seat_ids = [int(value) for value in request.form.getlist("seat_ids")]
        reference = make_reservation(session["user_id"], screening_id, seat_ids)
    except (ValueError, TypeError) as exc:
        flash(str(exc), "error")
        return redirect(url_for("screening_detail", screening_id=screening_id))
    flash("Réservation confirmée.")
    return redirect(url_for("ticket", reference=reference))


@app.route("/inscription", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username, password = request.form.get("username", "").strip(), request.form.get("password", "")
        if len(username) < 3 or len(password) < 8:
            flash("Choisissez un identifiant de 3 caractères et un mot de passe de 8 caractères minimum.", "error")
        else:
            try:
                cursor = get_db().execute("INSERT INTO users(username,password_hash) VALUES(?,?)",
                                          (username, generate_password_hash(password)))
                get_db().commit()
                session.update(user_id=cursor.lastrowid, username=username, is_admin=False)
                return redirect(url_for("home"))
            except sqlite3.IntegrityError:
                flash("Cet identifiant existe déjà.", "error")
    return page("Créer un compte", """
      <h1>Créer un compte</h1><form method="post"><input type="hidden" name="csrf" value="{{ csrf }}">
      <p><label>Identifiant <input name="username" required minlength="3"></label></p>
      <p><label>Mot de passe <input name="password" type="password" required minlength="8"></label></p><button>Créer le compte</button></form>
    """)


@app.route("/connexion", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = get_db().execute("SELECT * FROM users WHERE username=?", (request.form.get("username", "").strip(),)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session.update(user_id=user["id"], username=user["username"], is_admin=bool(user["is_admin"]))
            target = request.args.get("next", "")
            return redirect(target if target.startswith("/") and not target.startswith("//") else url_for("home"))
        flash("Identifiant ou mot de passe incorrect.", "error")
    return page("Connexion", """
      <h1>Connexion</h1><form method="post"><input type="hidden" name="csrf" value="{{ csrf }}">
      <p><label>Identifiant <input name="username" required></label></p>
      <p><label>Mot de passe <input name="password" type="password" required></label></p><button>Se connecter</button></form>
    """)


@app.post("/deconnexion")
def logout():
    session.clear()
    return redirect(url_for("home"))


@app.get("/mes-billets")
@login_required
def my_reservations():
    rows = get_db().execute("""
      SELECT r.reference,r.status,s.starts_at,f.title,room.name AS room_name
      FROM reservations r JOIN screenings s ON s.id=r.screening_id JOIN films f ON f.id=s.film_id
      JOIN rooms room ON room.id=s.room_id WHERE r.user_id=? ORDER BY r.created_at DESC
    """, (session["user_id"],)).fetchall()
    return page("Mes billets", """
      <h1>Mes réservations</h1>{% for r in rows %}<article class="card"><b>{{ r.title }}</b> · {{ r.starts_at|date_label }} · {{ r.room_name }}
      <p>{{ r.status }} · {{ r.reference }} · <a href="{{ url_for('ticket',reference=r.reference) }}">Voir le billet</a></p></article>
      {% else %}<p>Aucune réservation.</p>{% endfor %}
    """, rows=rows)


@app.route("/billet/<reference>", methods=["GET", "POST"])
@login_required
def ticket(reference):
    db = get_db()
    reservation = db.execute("""
      SELECT r.*,s.starts_at,s.price,f.title,room.name AS room_name FROM reservations r
      JOIN screenings s ON s.id=r.screening_id JOIN films f ON f.id=s.film_id JOIN rooms room ON room.id=s.room_id
      WHERE r.reference=?
    """, (reference,)).fetchone()
    if not reservation or (reservation["user_id"] != session["user_id"] and not session.get("is_admin")):
        abort(404)
    if request.method == "POST":
        if reservation["status"] == "confirmed":
            db.execute("UPDATE reservations SET status='cancelled' WHERE id=?", (reservation["id"],))
            db.execute("UPDATE reserved_seats SET active=0 WHERE reservation_id=?", (reservation["id"],))
            db.commit()
            flash("Réservation annulée ; les places sont de nouveau disponibles.")
        return redirect(url_for("ticket", reference=reference))
    seats = db.execute("""
      SELECT s.row_name,s.number FROM reserved_seats rs JOIN seats s ON s.id=rs.seat_id
      WHERE rs.reservation_id=? AND rs.active=1 ORDER BY s.row_name,s.number
    """, (reservation["id"],)).fetchall()
    return page("Billet numérique", """
      <article class="box"><p>Billet numérique · <b>{{ r.reference }}</b></p><h1>{{ r.title }}</h1>
      <p>{{ r.starts_at|date_label }} · {{ r.room_name }}</p><p>{{ seats|length }} place(s) : {% for s in seats %}{{ s.row_name }}{{ s.number }}{% if not loop.last %}, {% endif %}{% endfor %}</p>
      <p>Statut : {{ r.status }}{% if r.checked_in %} · Déjà contrôlé{% endif %}</p>
      {% if r.status=='confirmed' %}<form method="post"><input type="hidden" name="csrf" value="{{ csrf }}"><button>Annuler la réservation</button></form>{% endif %}</article>
    """, r=reservation, seats=seats)


@app.get("/admin")
@admin_required
def admin_home():
    rows = get_db().execute("""
      SELECT s.id,s.starts_at,s.status,s.price,f.title,room.name AS room_name,room.capacity,
      (SELECT COUNT(*) FROM reserved_seats rs WHERE rs.screening_id=s.id AND rs.active=1) AS booked
      FROM screenings s JOIN films f ON f.id=s.film_id JOIN rooms room ON room.id=s.room_id ORDER BY s.starts_at
    """).fetchall()
    films = get_db().execute("SELECT id,title FROM films ORDER BY title").fetchall()
    rooms = get_db().execute("SELECT id,name FROM rooms ORDER BY name").fetchall()
    return page("Administration", """
      <h1>Administration</h1><h2>Programmation et remplissage</h2>
      <table><tr><th>Séance</th><th>Salle</th><th>Réservées</th><th>Capacité</th><th>Remplissage</th><th>Statut</th><th></th></tr>
      {% for r in rows %}<tr><td>{{ r.title }} · {{ r.starts_at|date_label }}</td><td>{{ r.room_name }}</td><td>{{ r.booked }}</td><td>{{ r.capacity }}</td>
      <td>{{ (100*r.booked/r.capacity)|round|int }}%</td><td>{{ r.status }}</td><td>{% if r.status=='scheduled' %}<form method="post" action="{{ url_for('cancel_screening',screening_id=r.id) }}"><input type="hidden" name="csrf" value="{{ csrf }}"><button>Annuler</button></form>{% endif %}</td></tr>{% endfor %}</table>
      <h2>Ajouter une séance</h2><form method="post" action="{{ url_for('add_screening') }}"><input type="hidden" name="csrf" value="{{ csrf }}">
      <label>Film <select name="film_id">{% for f in films %}<option value="{{ f.id }}">{{ f.title }}</option>{% endfor %}</select></label>
      <label>Salle <select name="room_id">{% for room in rooms %}<option value="{{ room.id }}">{{ room.name }}</option>{% endfor %}</select></label>
      <label>Date et heure <input type="datetime-local" name="starts_at" required></label><label>Prix <input type="number" name="price" value="10" min="0" step="0.01"></label><button>Ajouter</button></form>
    """, rows=rows, films=films, rooms=rooms)


@app.post("/admin/seances/ajouter")
@admin_required
def add_screening():
    try:
        film_id, room_id = int(request.form["film_id"]), int(request.form["room_id"])
        start = datetime.fromisoformat(request.form["starts_at"]).astimezone()
        price = max(0, float(request.form.get("price", "10")))
        db = get_db()
        film = db.execute("SELECT duration FROM films WHERE id=?", (film_id,)).fetchone()
        if not film:
            raise ValueError("Film introuvable.")
        end = start + timedelta(minutes=film["duration"])
        existing = db.execute("SELECT s.starts_at,f.duration FROM screenings s JOIN films f ON f.id=s.film_id WHERE s.room_id=? AND s.status='scheduled'", (room_id,)).fetchall()
        for row in existing:
            other_start = datetime.fromisoformat(row["starts_at"])
            other_end = other_start + timedelta(minutes=row["duration"])
            if start < other_end and other_start < end:
                raise ValueError("La salle est déjà occupée sur ce créneau.")
        db.execute("INSERT INTO screenings(film_id,room_id,starts_at,price) VALUES(?,?,?,?)",
                   (film_id, room_id, start.isoformat(timespec="minutes"), price))
        db.commit()
        flash("Séance ajoutée au programme.")
    except (KeyError, ValueError) as exc:
        flash(str(exc) or "Vérifiez les informations de la séance.", "error")
    return redirect(url_for("admin_home"))


@app.post("/admin/seances/<int:screening_id>/annuler")
@admin_required
def cancel_screening(screening_id):
    db = get_db()
    count = db.execute("SELECT COUNT(*) FROM reservations WHERE screening_id=? AND status='confirmed'", (screening_id,)).fetchone()[0]
    db.execute("UPDATE screenings SET status='cancelled' WHERE id=?", (screening_id,))
    db.commit()
    flash(f"Séance annulée. {count} réservation(s) confirmée(s) à traiter.", "warning" if count else "")
    return redirect(url_for("admin_home"))


@app.post("/admin/billet/<reference>/controler")
@admin_required
def check_in(reference):
    db = get_db()
    db.execute("UPDATE reservations SET checked_in=1 WHERE reference=? AND status='confirmed'", (reference,))
    db.commit()
    return redirect(url_for("ticket", reference=reference))


@app.get("/api/seances/")
def api_screenings():
    return jsonify(results=[{
        "id": s["id"], "film": s["title"], "starts_at": s["starts_at"], "room": s["room_name"],
        "available_places": s["available"], "status": s["status"]
    } for s in upcoming_screenings()])


@app.get("/api/seances/<int:screening_id>/places/")
def api_places(screening_id):
    db = get_db()
    screening = db.execute(
        "SELECT s.room_id,r.capacity FROM screenings s JOIN rooms r ON r.id=s.room_id WHERE s.id=?",
        (screening_id,),
    ).fetchone()
    if not screening:
        return jsonify(error="Séance introuvable."), 404
    seats = db.execute("""
      SELECT st.id,st.row_name,st.number,EXISTS(SELECT 1 FROM reserved_seats rs WHERE rs.screening_id=? AND rs.seat_id=st.id AND rs.active=1) AS taken
      FROM seats st WHERE st.room_id=? ORDER BY st.row_name,st.number
    """, (screening_id, screening["room_id"])).fetchall()
    available = db.execute("SELECT COUNT(*) FROM reserved_seats WHERE screening_id=? AND active=1", (screening_id,)).fetchone()[0]
    return jsonify(screening_id=screening_id, available_count=max(0, screening["capacity"]-available),
                   seats=[{"id": s["id"], "row": s["row_name"], "number": s["number"], "available": not bool(s["taken"])} for s in seats])


@app.post("/api/seances/<int:screening_id>/reservations/")
@login_required
def api_reserve(screening_id):
    try:
        seat_ids = [int(value) for value in request.get_json(force=True).get("seat_ids", [])]
        reference = make_reservation(session["user_id"], screening_id, seat_ids)
        return jsonify(reference=reference, status="confirmed"), 201
    except (AttributeError, TypeError, ValueError) as exc:
        return jsonify(error=str(exc) or "Requête invalide."), 409


API_SCHEMA = {
    "openapi": "3.0.3", "info": {"title": "API La Grande Cinéma", "version": "1.0"},
    "paths": {
        "/api/seances/": {"get": {"summary": "Lister les séances", "responses": {"200": {"description": "Séances et disponibilités"}}}},
        "/api/seances/{screening_id}/places/": {"get": {"summary": "Voir les places", "parameters": [{"name": "screening_id", "in": "path", "required": True, "schema": {"type": "integer"}}], "responses": {"200": {"description": "Places disponibles"}, "404": {"description": "Séance absente"}}}},
        "/api/seances/{screening_id}/reservations/": {"post": {"summary": "Réserver des places (connexion requise)", "parameters": [{"name": "screening_id", "in": "path", "required": True, "schema": {"type": "integer"}}], "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "required": ["seat_ids"], "properties": {"seat_ids": {"type": "array", "items": {"type": "integer"}, "minItems": 1}}}}}}, "responses": {"201": {"description": "Réservation confirmée"}, "401": {"description": "Connexion requise"}, "409": {"description": "Place indisponible"}}}}
    }
}


@app.get("/api/schema.json")
def api_schema():
    return jsonify(API_SCHEMA)


@app.get("/api/docs/")
def api_docs():
    return render_template_string("""<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>API — La Grande Cinéma</title><link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css"></head><body><div id="swagger-ui"></div><script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script><script>SwaggerUIBundle({url:'{{ url_for('api_schema') }}',dom_id:'#swagger-ui'});</script></body></html>""")


def create_admin():
    username = input("Identifiant administrateur : ").strip()
    password = getpass("Mot de passe (8 caractères minimum) : ")
    if len(username) < 3 or len(password) < 8:
        raise SystemExit("Identifiant ou mot de passe trop court.")
    db = sqlite3.connect(DATABASE_PATH)
    try:
        db.execute("INSERT INTO users(username,password_hash,is_admin) VALUES(?,?,1)",
                   (username, generate_password_hash(password)))
        db.commit()
        print("Compte administrateur créé.")
    except sqlite3.IntegrityError:
        raise SystemExit("Cet identifiant existe déjà.")
    finally:
        db.close()


init_db()

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "init-demo":
        seed_demo()
        print("Données de démonstration créées.")
    elif len(sys.argv) > 1 and sys.argv[1] == "create-admin":
        create_admin()
    else:
        app.run(host="127.0.0.1", port=5000, debug=os.getenv("FLASK_DEBUG") == "1")
