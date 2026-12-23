# Entrega de Bolsón Navideño - UCR · Colonias Unidas
import csv
import io
import os
import re
import sqlite3
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

from fpdf import FPDF
from fpdf.fonts import FontFace
from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template,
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
    db.execute("""CREATE TABLE IF NOT EXISTS beneficiarios (
        dni TEXT PRIMARY KEY, nombre TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS padron (
        dni TEXT PRIMARY KEY, nombre TEXT, clase TEXT, domicilio TEXT, busqueda TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS ajustes (
        clave TEXT PRIMARY KEY, valor TEXT)""")
    hay_admin = db.execute(
        "SELECT 1 FROM usuarios WHERE rol='admin' LIMIT 1").fetchone()
    if not hay_admin:
        db.execute(
            "INSERT OR REPLACE INTO usuarios VALUES (?,?,?,1)",
            (config.ADMIN_USER, generate_password_hash(config.ADMIN_PASSWORD), "admin"))
    db.commit()
    db.close()


init_db()  # corre al importar (también en PythonAnywhere)


PREFIJO_SIN_DNI = "SD-"


def ver_dni(dni):
    """DNI para mostrar: las entregas sin DNI se guardan con clave interna 'SD-...'."""
    return "sin DNI" if (dni or "").startswith(PREFIJO_SIN_DNI) else dni


app.jinja_env.filters["ver_dni"] = ver_dni


def normalizar(texto):
    """Minúsculas y sin tildes, para buscar 'gutierrez' y encontrar 'GUTIÉRREZ'."""
    t = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower()


def ahora():
    return datetime.now(TZ).strftime("%d/%m/%Y %H:%M:%S")


def entrega_pausada():
    f = get_db().execute("SELECT valor FROM ajustes WHERE clave='pausa'").fetchone()
    return f is not None and f["valor"] == "1"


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
def entregas_visibles(limite=-1):
    """Más nuevas primero. El admin ve todas; el resto, solo las que cargó."""
    filtro, params = "", []
    if g.user["rol"] != "admin":
        filtro, params = "WHERE repartidor=?", [g.user["usuario"]]
    return get_db().execute(
        f"SELECT * FROM entregas {filtro} ORDER BY rowid DESC LIMIT ?",
        params + [limite]).fetchall()


@app.route("/", methods=["GET", "POST"])
@login_requerido
def index():
    db = get_db()
    if request.method == "POST":
        if entrega_pausada():
            flash("La entrega está en pausa: no se registró.", "error")
            return redirect(url_for("index"))
        # Normalizar DNI: sacar puntos, espacios y cualquier otra cosa no numérica
        dni = re.sub(r"[.\s]", "", request.form.get("dni", ""))
        nombre = request.form.get("nombre", "").strip()
        if dni and not re.fullmatch(r"\d{7,8}", dni):
            flash("DNI inválido: deben ser 7 u 8 números (o dejalo vacío).", "error")
            return redirect(url_for("index"))
        if not dni:
            # Sin DNI: clave interna única (la tabla usa el DNI como clave primaria)
            dni = PREFIJO_SIN_DNI + uuid.uuid4().hex[:8].upper()
        if not nombre:
            flash("Falta el nombre y apellido.", "error")
            return redirect(url_for("index"))
        ben = db.execute("SELECT nombre FROM beneficiarios WHERE dni=?", (dni,)).fetchone()
        if ben:
            flash(f"NO ENTREGAR|DNI {dni} es beneficiario de Ñachec: ya recibe su bolsa de Ñachec.", "ben")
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
    ultimas = entregas_visibles(limite=20)
    return render_template("index.html", user=g.user, total=total, mias=mias, ultimas=ultimas,
                           pausado=entrega_pausada())


@app.route("/admin/pausa", methods=["POST"])
@admin_requerido
def pausa():
    """Pausa o reanuda la entrega para todos (se manda el valor, así un doble clic no la revierte)."""
    db = get_db()
    valor = "1" if request.form.get("pausar") == "1" else "0"
    db.execute("INSERT OR REPLACE INTO ajustes VALUES ('pausa', ?)", (valor,))
    db.commit()
    return redirect(url_for("index"))


@app.route("/buscar")
@login_requerido
def buscar():
    """Busca en el padrón por nombre/apellido (palabras en cualquier orden)."""
    palabras = normalizar(request.args.get("q", "")).split()
    if not palabras or sum(len(p) for p in palabras) < 3:
        return jsonify([])
    db = get_db()
    cond = " AND ".join("busqueda LIKE ?" for _ in palabras)
    filas = db.execute(
        f"SELECT * FROM padron WHERE {cond} ORDER BY nombre LIMIT 12",
        [f"%{p}%" for p in palabras]).fetchall()
    out = []
    for f in filas:
        estado, detalle = "libre", ""
        if db.execute("SELECT 1 FROM beneficiarios WHERE dni=?", (f["dni"],)).fetchone():
            estado = "ben"
        else:
            e = db.execute("SELECT repartidor, fecha FROM entregas WHERE dni=?",
                           (f["dni"],)).fetchone()
            if e:
                estado, detalle = "ya", f"Entregado por {e['repartidor']} el {e['fecha']}"
        edad = datetime.now(TZ).year - int(f["clase"]) if f["clase"] else None
        out.append({"dni": f["dni"], "nombre": f["nombre"], "edad": edad,
                    "domicilio": f["domicilio"], "estado": estado, "detalle": detalle})
    return jsonify(out)


@app.route("/recibieron")
@login_requerido
def recibieron():
    """Lista de quienes ya recibieron, agrupada por día, con buscador."""
    dias = {}
    for e in entregas_visibles():
        dni = ver_dni(e["dni"])
        dia = e["fecha"][:10]  # dd/mm/aaaa
        dias.setdefault(dia, []).append({
            "clave": e["dni"], "dni": dni, "nombre": e["nombre"],
            "repartidor": e["repartidor"], "hora": e["fecha"][11:16],
            "busqueda": normalizar(f"{e['nombre']} {dni}")})
    grupos = [{"fecha": d, "iso": "-".join(reversed(d.split("/"))), "entregas": lista}
              for d, lista in dias.items()]
    repartidores = sorted({x["repartidor"] for d in grupos for x in d["entregas"]}, key=str.lower)
    return render_template("recibieron.html", user=g.user, grupos=grupos, repartidores=repartidores,
                           total=sum(len(x["entregas"]) for x in grupos))


@app.route("/admin/entregas/borrar", methods=["POST"])
@admin_requerido
def borrar_entrega():
    db = get_db()
    dni = request.form.get("dni", "")
    e = db.execute("SELECT nombre FROM entregas WHERE dni=?", (dni,)).fetchone()
    if e is None:
        flash("Esa entrega ya no existe.", "error")
    else:
        db.execute("DELETE FROM entregas WHERE dni=?", (dni,))
        db.commit()
        flash(f"Se eliminó la entrega de {e['nombre']}.", "ok")
    return redirect(url_for("recibieron"))


@app.route("/exportar.csv")
@admin_requerido
def exportar():
    filas = get_db().execute(
        "SELECT dni, nombre, repartidor, fecha FROM entregas ORDER BY rowid").fetchall()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["DNI", "Nombre", "Repartidor", "Fecha"])
    for f in filas:
        w.writerow([ver_dni(f["dni"]) if f["dni"].startswith(PREFIJO_SIN_DNI) else f["dni"]] + list(f)[1:])
    # BOM para que Excel lea bien los acentos
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=entregas.csv"})


def _l1(texto):
    """Las fuentes base del PDF son latin-1: reemplaza lo que no entre (ej. emojis)."""
    return (texto or "").encode("latin-1", "replace").decode("latin-1")


GRIS = FontFace(emphasis="BOLD", color=(30, 30, 30), fill_color=(235, 235, 235))


class PDF(FPDF):
    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", size=8)
        self.set_text_color(120)
        self.cell(0, 6, f"Página {self.page_no()}/{{nb}}", align="C")


@app.route("/exportar/<dia>.pdf")
@admin_requerido
def exportar_pdf(dia):
    """PDF de un solo día (dia = aaaa-mm-dd)."""
    try:
        fecha = datetime.strptime(dia, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        abort(404)
    db = get_db()
    filas = db.execute(
        "SELECT dni, nombre, repartidor, fecha FROM entregas "
        "WHERE substr(fecha,1,10)=? ORDER BY rowid", (fecha,)).fetchall()
    if not filas:
        abort(404)
    por_rep = db.execute(
        "SELECT repartidor, COUNT(*) n FROM entregas WHERE substr(fecha,1,10)=? "
        "GROUP BY repartidor ORDER BY n DESC", (fecha,)).fetchall()

    pdf = PDF(orientation="P", unit="mm", format="A4")
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    # Encabezado
    pdf.set_fill_color(200, 16, 46)
    pdf.set_text_color(255)
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 12, _l1("Entrega de Bolsón Navideño"), fill=True, new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.set_font("Helvetica", size=10)
    pdf.cell(0, 7, _l1("UCR · Colonias Unidas"), fill=True, new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.set_text_color(30)
    pdf.set_fill_color(255, 255, 255)  # que las tablas no hereden el rojo
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, f"Entregas del día {fecha}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    pdf.cell(0, 6, f"Generado: {ahora()}  |  Por: {g.user['usuario']}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, f"Total de bolsones entregados en el día: {len(filas)}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # Resumen por repartidor
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, "Resumen por repartidor", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    with pdf.table(col_widths=(120, 60), width=180, text_align=("LEFT", "RIGHT"), headings_style=GRIS) as t:
        r = t.row()
        r.cell("Repartidor")
        r.cell("Entregas")
        for x in por_rep:
            r = t.row()
            r.cell(_l1(x["repartidor"]))
            r.cell(str(x["n"]))
    pdf.ln(5)

    # Detalle: una tabla por cada persona que entregó (mismo orden que el resumen)
    for x in por_rep:
        if pdf.will_page_break(30):  # que el título no quede solo al pie
            pdf.add_page()
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 7, _l1(f"Entregó {x['repartidor']} ({x['n']})"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=9)
        with pdf.table(col_widths=(10, 24, 100, 46), width=180,
                       text_align=("RIGHT", "LEFT", "LEFT", "LEFT"), headings_style=GRIS) as t:
            r = t.row()
            for h in ("N°", "DNI", "Nombre y apellido", "Fecha y hora"):
                r.cell(h)
            suyas = [f for f in filas if f["repartidor"] == x["repartidor"]]
            for i, f in enumerate(suyas, 1):
                r = t.row()
                r.cell(str(i))
                r.cell(ver_dni(f["dni"]))
                r.cell(_l1(f["nombre"]) or "-")
                r.cell(f["fecha"])
        pdf.ln(5)

    return Response(bytes(pdf.output()), mimetype="application/pdf",
                    headers={"Content-Disposition": f"inline; filename=entregas-{dia}.pdf"})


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
