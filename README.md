# Entrega de Bolsón Navideño · UCR · Colonias Unidas

Flask + SQLite. Un DNI solo puede recibir un bolsón (clave primaria en la base).

## Correr local (Windows)
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py
```
Abrir http://127.0.0.1:5000 → usuario `Tato`, contraseña `1234`.

## Subir a PythonAnywhere (cuenta gratis)
1. Entrá a pythonanywhere.com → **Files** → carpeta `/home/TUUSUARIO/` → creá `bolson/` y subí
   `app.py`, `config.py`, `requirements.txt`, `templates/` y `static/` (o desde **Consoles → Bash**:
   `git clone URL_DE_TU_REPO bolson`). No subas `venv/` ni `*.db`.
2. El repo es público, así que los valores reales NO van en `config.py`. En PythonAnywhere creá
   `bolson/config_local.py` (Files → New file) con:
   ```python
   SECRET_KEY = "un-texto-largo-al-azar"
   ADMIN_USER = "Tato"
   ADMIN_PASSWORD = "la-clave-que-quieras"
   ```
   El admin se crea solo la primera vez que arranca la app (si no hay ninguno).
3. Pestaña **Web** → **Add a new web app** → Next → **Manual configuration** → elegí Python 3.10
   (o la más nueva que ofrezca) → Next.
4. En la pestaña Web, sección **Code**, abrí el link de **WSGI configuration file** y borrá todo
   el contenido. Pegá esto (cambiá `TUUSUARIO`):
   ```python
   import sys
   path = '/home/TUUSUARIO/bolson'
   if path not in sys.path:
       sys.path.insert(0, path)
   from app import app as application
   ```
5. Flask ya viene instalado en PythonAnywhere. Si da error de import, abrí **Consoles → Bash** y corré:
   `pip3.10 install --user -r /home/TUUSUARIO/bolson/requirements.txt` (usá la misma versión de Python que elegiste).
6. Pestaña **Web** → botón verde **Reload**. Abrí `TUUSUARIO.pythonanywhere.com`.
7. Cuenta gratis: hay que apretar "Run until 3 months from today" en la pestaña Web de vez en cuando para que no se baje.

## Cambiar el admin inicial
Está en `config.py` (`ADMIN_USER`, `ADMIN_PASSWORD`). Solo se usa si **no existe ningún admin** en la base.
Si ya arrancó, cambiá la clave desde el Panel de admin. Para empezar de cero, borrá `bolsones.db` y recargá.

## Respaldo de la base
Pestaña **Files** → `/home/TUUSUARIO/bolson/bolsones.db` → clic en el nombre para descargarlo.
Conviene bajarlo cada tanto durante el reparto. También está el botón **Exportar CSV** (solo admin).
