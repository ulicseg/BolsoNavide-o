# Borra TODAS las entregas (para limpiar después de las pruebas). No toca los usuarios.
# Uso:  python borrar_entregas.py        (pide confirmación)
#       python borrar_entregas.py --si   (sin preguntar)
import os
import sqlite3
import sys

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bolsones.db")

if not os.path.exists(DB_PATH):
    sys.exit("No existe bolsones.db: no hay nada que borrar.")

db = sqlite3.connect(DB_PATH, timeout=10)
try:
    n = db.execute("SELECT COUNT(*) FROM entregas").fetchone()[0]
except sqlite3.OperationalError:
    sys.exit("La base todavía no tiene tabla de entregas.")

print(f"Hay {n} entrega(s) en {DB_PATH}")
if n == 0:
    sys.exit("Nada que borrar.")

if "--si" not in sys.argv and input("¿Borrarlas todas? Escribí BORRAR para confirmar: ").strip() != "BORRAR":
    sys.exit("Cancelado, no se borró nada.")

db.execute("DELETE FROM entregas")
db.commit()
db.close()
print(f"Listo: {n} entrega(s) borradas. Los usuarios siguen igual.")
