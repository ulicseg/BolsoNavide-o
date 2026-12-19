# Configuración de la app. Cambiá estos valores antes de usarla en serio.

# Clave para firmar las sesiones. Poné cualquier texto largo y secreto.
SECRET_KEY = "cambiar-por-un-texto-largo-y-secreto-1f8a9c"

# Admin inicial: se crea solo al arrancar si no existe ningún admin.
ADMIN_USER = "Tato"
ADMIN_PASSWORD = "1234"

# El repo es público: los valores reales van en config_local.py (no se sube a GitHub).
# Si existe, pisa los de arriba. Ejemplo de contenido:
#   SECRET_KEY = "texto-largo-al-azar"
#   ADMIN_PASSWORD = "otra-clave"
try:
    from config_local import *  # noqa
except ImportError:
    pass
