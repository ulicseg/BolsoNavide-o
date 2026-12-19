# Entrega de Bolsón Navideño - UCR · Colonias Unidas
import csv
import io
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import (Flask, Response, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import config

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("America/Argentina/Cordoba")
except Exception:  # si falta tzdata: Argentina es UTC-3 todo el año
    TZ = timezone(timedelta(hours=-3))

# Ruta ABSOLUTA de la base (PythonAnywhere no corre desde la carpeta del proyecto)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "bolsones.db")

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"


# ---------- Base de datos ----------
def get_db():
    """Una conexión por request."""
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH, timeout=10)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def cerrar_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Crea tablas y el admin inicial si no existe ninguno."""
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.execute("""CREATE TABLE IF NOT EXISTS usuarios (
        usuario TEXT PRIMARY KEY, password_hash TEXT NOT NULL,
        rol TEXT NOT NULL, activo INTEGER NOT NULL DEFAULT 1)""")
    db.execute("""CREATE TABLE IF NOT EXISTS entregas (
        dni TEXT PRIMARY KEY, nombre TEXT, repartidor TEXT, fecha TEXT)""")
    hay_admin = db.execute(
        "SELECT 1 FROM usuarios WHERE rol='admin' LIMIT 1").fetchone()
    if not hay_admin:
        db.execute(
            "INSERT OR REPLACE INTO usuarios VALUES (?,?,?,1)",
            (config.ADMIN_USER, generate_password_hash(config.ADMIN_PASSWORD), "admin"))
    db.commit()
    db.close()


init_db()  # corre al importar (también en PythonAnywhere)


def ahora():
    return datetime.now(TZ).strftime("%d/%m/%Y %H:%M:%S")


# ---------- Login / permisos ----------
def usuario_actual():
    """Devuelve el usuario logueado si sigue activo, o None."""
    nombre = session.get("usuario")
    if not nombre:
        return None
    u = get_db().execute("SELECT * FROM usuarios WHERE usuario=?", (nombre,)).fetchone()
    if u is None or not u["activo"]:
        session.clear()
        return None
    return u


def login_requerido(f):
    @wraps(f)
    def wrapper(*a, **kw):
        g.user = usuario_actual()
        if g.user is None:
            return redirect(url_for("login"))
        return f(*a, **kw)
    return wrapper


def admin_requerido(f):
    @wraps(f)
    @login_requerido
    def wrapper(*a, **kw):
        if g.user["rol"] != "admin":
            return redirect(url_for("index"))
        return f(*a, **kw)
    return wrapper


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        nombre = request.form.get("usuario", "").strip()
        clave = request.form.get("password", "")
        u = get_db().execute("SELECT * FROM usuarios WHERE usuario=?", (nombre,)).fetchone()
        if u and u["activo"] and check_password_hash(u["password_hash"], clave):
            session.clear()
            session["usuario"] = u["usuario"]
            return redirect(url_for("index"))
        flash("Usuario o contraseña incorrectos.", "error")
    return render_template("login.html")


@app.route("/salir", methods=["POST"])
def salir():
    session.clear()
    return redirect(url_for("login"))


# ---------- Pantalla de entregas ----------
@app.route("/", methods=["GET", "POST"])
@login_requerido
def index():
    db = get_db()
    if request.method == "POST":
        # Normalizar DNI: sacar puntos, espacios y cualquier otra cosa no numérica
        dni = re.sub(r"[.\s]", "", request.form.get("dni", ""))
        nombre = request.form.get("nombre", "").strip()
        if not re.fullmatch(r"\d{7,8}", dni):
            flash("DNI inválido: deben ser 7 u 8 números.", "error")
            return redirect(url_for("index"))
        try:
            # INSERT directo: la clave primaria evita duplicados aunque
            # dos repartidores carguen el mismo DNI a la vez.
            db.execute("INSERT INTO entregas (dni, nombre, repartidor, fecha) VALUES (?,?,?,?)",
                       (dni, nombre, g.user["usuario"], ahora()))
            db.commit()
            flash("Entregado ✔", "ok")
        except sqlite3.IntegrityError:
            e = db.execute("SELECT * FROM entregas WHERE dni=?", (dni,)).fetchone()
            flash(f"YA RECIBIÓ|DNI {dni} · Entregado por {e['repartidor']} el {e['fecha']}", "dup")
        return redirect(url_for("index"))

    total = db.execute("SELECT COUNT(*) FROM entregas").fetchone()[0]
    mias = db.execute("SELECT COUNT(*) FROM entregas WHERE repartidor=?",
                      (g.user["usuario"],)).fetchone()[0]
    ultimas = db.execute("SELECT * FROM entregas ORDER BY rowid DESC LIMIT 20").fetchall()
    return render_template("index.html", user=g.user, total=total, mias=mias, ultimas=ultimas)


@app.route("/exportar.csv")
@admin_requerido
def exportar():
    filas = get_db().execute(
        "SELECT dni, nombre, repartidor, fecha FROM entregas ORDER BY rowid").fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["DNI", "Nombre", "Repartidor", "Fecha"])
    for f in filas:
        w.writerow(list(f))
    # BOM para que Excel lea bien los acentos
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=entregas.csv"})


# ---------- Panel de admin ----------
@app.route("/admin")
@admin_requerido
def admin():
    usuarios = get_db().execute("""
        SELECT u.usuario, u.rol, u.activo, COUNT(e.dni) AS entregas
        FROM usuarios u LEFT JOIN entregas e ON e.repartidor = u.usuario
        GROUP BY u.usuario ORDER BY u.usuario""").fetchall()
    return render_template("admin.html", usuarios=usuarios, user=g.user)


@app.route("/admin/crear", methods=["POST"])
@admin_requerido
def crear_usuario():
    nombre = request.form.get("usuario", "").strip()
    clave = request.form.get("password", "")
    rol = request.form.get("rol", "repartidor")
    if rol not in ("admin", "repartidor"):
        rol = "repartidor"
    if not nombre or len(clave) < 1:
        flash("Falta usuario o contraseña.", "error")
    else:
        try:
            db = get_db()
            db.execute("INSERT INTO usuarios VALUES (?,?,?,1)",
                       (nombre, generate_password_hash(clave), rol))
            db.commit()
            flash(f"Usuario {nombre} creado.", "ok")
        except sqlite3.IntegrityError:
            flash("Ese usuario ya existe.", "error")
    return redirect(url_for("admin"))


@app.route("/admin/clave", methods=["POST"])
@admin_requerido
def cambiar_clave():
    nombre = request.form.get("usuario", "")
    clave = request.form.get("password", "")
    if len(clave) < 1:
        flash("Escribí la nueva contraseña.", "error")
    else:
        db = get_db()
        db.execute("UPDATE usuarios SET password_hash=? WHERE usuario=?",
                   (generate_password_hash(clave), nombre))
        db.commit()
        flash(f"Contraseña de {nombre} cambiada.", "ok")
    return redirect(url_for("admin"))


@app.route("/admin/estado", methods=["POST"])
@admin_requerido
def cambiar_estado():
    nombre = request.form.get("usuario", "")
    if nombre == g.user["usuario"]:
        flash("No podés desactivarte a vos mismo.", "error")
    else:
        db = get_db()
        db.execute("UPDATE usuarios SET activo = 1 - activo WHERE usuario=?", (nombre,))
        db.commit()
    return redirect(url_for("admin"))


if __name__ == "__main__":
    app.run(debug=True)
