from datetime import datetime
from sqlalchemy import text
from app.db import engine  # un único engine compartido
from app.utils.logger import log

def registrar_fallo(codigo, tipo, categoria, subcategoria, grupo, paso, mensaje):
    query = text("""
        INSERT INTO tickets_guardado_fallido
            (incidente_codigo, tipo, categoria, subcategoria, grupo,
             paso, mensaje_error, fecha_deteccion, notificado)
        VALUES (:codigo, :tipo, :categoria, :subcategoria, :grupo,
                :paso, :mensaje, :fecha, FALSE)
    """)
    try:
        with engine.begin() as conn:
            conn.execute(query, {"codigo": codigo, "tipo": tipo, "categoria": categoria,
                                 "subcategoria": subcategoria, "grupo": grupo, "paso": paso,
                                 "mensaje": mensaje, "fecha": datetime.now()})
    except Exception as e:
        log("error", "No se pudo registrar el fallo en BD", incident_code=codigo, db_error=str(e))