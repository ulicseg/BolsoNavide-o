# Carga el padrón de Colonias Unidas (PDF del registro de electores) en la tabla `padron`.
# Uso:  python importar_padron.py "Colonias Unidas.pdf"
# Reemplaza el padrón completo cada vez. Necesita: pip install pypdf
# El PDF tiene datos personales y el repo es público: NO subirlo a GitHub.
import re
import sqlite3
import sys

import pypdf

from app import DB_PATH, init_db, normalizar

if len(sys.argv) != 2:
    sys.exit('Uso: python importar_padron.py "archivo.pdf"')

# "  4  18598051 1967 ACEVEDO ERMELINDA, EX PLAYA S/N, DNI-EC"
fila = re.compile(r"^\s*\d+\s+(\d{7,8})\s+(\d{4})\s+([^,]+),\s*(.*)$")
tipo = re.compile(r",\s*(DNI|DNID|DNIT|DNI-E[ABC]|L|M|F)\s*$")

datos = {}
for pagina in pypdf.PdfReader(sys.argv[1]).pages:
    for linea in pagina.extract_text().split("\n"):
        m = fila.match(linea)
        if not m:
            continue
        dni, clase, nombre, dom = m.groups()
        dom = tipo.sub("", dom).strip()
        datos[dni] = (dni, nombre.strip(), clase, dom, normalizar(nombre))

init_db()
db = sqlite3.connect(DB_PATH)
db.execute("DELETE FROM padron")
db.executemany("INSERT INTO padron VALUES (?,?,?,?,?)", datos.values())
db.commit()
db.close()
print(f"Listo: {len(datos)} personas cargadas del padrón.")
