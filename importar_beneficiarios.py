# Carga los DNI de beneficiarios de Ñachec en la base (tabla `beneficiarios`).
# Uso:  python importar_beneficiarios.py "relevamiento Ñachec  2026.xlsx"
# Reemplaza la lista completa cada vez. Necesita: pip install openpyxl
# El Excel tiene datos personales y el repo es público: NO subirlo a GitHub.
import re
import sqlite3
import sys

import openpyxl

from app import DB_PATH, init_db

if len(sys.argv) != 2:
    sys.exit('Uso: python importar_beneficiarios.py "archivo.xlsx"')

ws = openpyxl.load_workbook(sys.argv[1], read_only=True, data_only=True).active
filas = ws.iter_rows(values_only=True)

# Buscar la fila de encabezados (la que tiene "DNI")
cols = None
for f in filas:
    celdas = [str(c).strip().upper() if c is not None else "" for c in f]
    if "DNI" in celdas:
        cols = (celdas.index("DNI"), celdas.index("APELLIDO/S"), celdas.index("NOMBRE/S"))
        break
if cols is None:
    sys.exit("No encontré la columna DNI en el Excel.")

datos = {}
for f in filas:
    dni = re.sub(r"\D", "", str(f[cols[0]] or ""))
    if re.fullmatch(r"\d{7,8}", dni):
        datos[dni] = f"{f[cols[1]] or ''} {f[cols[2]] or ''}".strip()

init_db()
db = sqlite3.connect(DB_PATH)
db.execute("DELETE FROM beneficiarios")
db.executemany("INSERT INTO beneficiarios VALUES (?,?)", datos.items())
db.commit()
db.close()
print(f"Listo: {len(datos)} DNI de beneficiarios cargados.")
