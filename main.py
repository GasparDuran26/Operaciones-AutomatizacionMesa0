import os
import glob
from typing import Optional
import joblib
import subprocess
import pandas as pd
import re
import logging
import json
from datetime import datetime
from unidecode import unidecode
from fastapi import Body, FastAPI,Depends, HTTPException, status, BackgroundTasks, UploadFile, File
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Union, Literal
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import ssl
from sentence_transformers import SentenceTransformer
import torch
import numpy as np
import ssl
import uuid
from fastapi.security import OAuth2PasswordBearer
from fastapi.security import HTTPBasicCredentials
from jose import jwt, JWTError
import io
import shutil

JWT_SECRET = os.getenv("JWT_SECRET")
JWT_ALGORITHM = "HS256"

# esqumas de entradas
class EmailRequest(BaseModel):
    to: str
    subject: str
    body: str
    name: Optional[str] = ""
class Ticket(BaseModel):
    code: str
    id: str
    titulo: str | None = ""
    descripcion: str | None = ""

class TicketCategoria(BaseModel):
    code:        str
    id:          str
    titulo:      str | None = ""
    descripcion: str | None = ""
    client_id:   str

class TicketSubcategoria(BaseModel):
    code:            str
    id:              str
    titulo:          str | None = ""
    descripcion:     str | None = ""
    client_id:       str
    categoria_padre: str 

class TicketGrupo(BaseModel):
    code:         str
    id:           str
    titulo:       str | None = ""
    descripcion:  str | None = ""
    client_id:    str
    tipo:         str
    categoria:    str
    subcategoria: str | None = ""         

class FeedbackCorreccionCategoria(BaseModel):
    id:                  str
    categoria_corregida: str      
    categoria_id:        str    
class TicketCompleto(BaseModel):
    code:        str
    id:          str
    titulo:      str | None = ""
    descripcion: str | None = ""
    client_id:   str  
class ConfirmacionTicketCompleto(BaseModel):
    id: str
class CorreccionTicketCompleto(BaseModel):
    id:                  str
    tipo_nombre:         Optional[str] = None
    categoria_nombre:    str
    categoria_id:        str
    subcategoria_nombre: Optional[str] = None
    subcategoria_id:     Optional[str] = None
    grupo_nombre:        Optional[str] = None
    grupo_id:            Optional[str] = None

# autentificacion imports
from fastapi.security import HTTPBasic, HTTPBasicCredentials
import secrets
import bcrypt
# ------------------------

from sqlalchemy import create_engine, text

DATABASE_URL = os.getenv("DATABASE_URL")
THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", 0.70))

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)

def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        hashed_password.encode("utf-8")
    )

security = HTTPBasic()

app = FastAPI(
    title="API Clasificador de Tickets",
    version="2.0"
)

# Cargar modelo

MODELS_DIR = "models"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CATEGORY_SCRIPTS_DIR = os.path.join(BASE_DIR, "PredictCategory")
GROUP_SCRIPTS_DIR = os.path.join(BASE_DIR, "PredictGroup")

modelo = None
mapa_ids = None
version_modelo = None

modelo_categoria    = None
version_categoria   = None
embedder_categoria  = None
 
modelo_subcategoria   = None
version_subcategoria  = None
embedder_subcategoria = None

modelo_grupo   = None
version_grupo  = None
embedder_grupo = None

oauth2_scheme_admin = OAuth2PasswordBearer(tokenUrl="/no-aplica", auto_error=False)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/no-aplica", auto_error=False)

# funcion para autentificar usuario

def autenticar_usuario(
    token: str = Depends(oauth2_scheme),
    credentials: HTTPBasicCredentials = Depends(HTTPBasic(auto_error=False)),
):
    # Camino 1: Bearer JWT (api-admin reenviando el token del usuario logueado)
    if token:
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        except JWTError:
            raise HTTPException(status_code=401, detail="Token inválido o expirado")

        username = payload.get("sub")
        if not username:
            raise HTTPException(status_code=401, detail="Token inválido")
        return username

    # Camino 2: Basic Auth (n8n u otros clientes de servicio, como ya funcionaba)
    if credentials:
        query = text("""
            SELECT username, password_hash, is_active
            FROM api_users
            WHERE username = :username
        """)
        with engine.connect() as conn:
            user = conn.execute(query, {"username": credentials.username}).mappings().first()

        if not user:
            raise HTTPException(status_code=401, detail="Credenciales inválidas", headers={"WWW-Authenticate": "Basic"})
        if not user["is_active"]:
            raise HTTPException(status_code=403, detail="Usuario inactivo")
        if not verify_password(credentials.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Credenciales inválidas", headers={"WWW-Authenticate": "Basic"})

        return user["username"]

    raise HTTPException(status_code=401, detail="Falta autenticación", headers={"WWW-Authenticate": "Bearer"})

def verificar_admin(
    token: str = Depends(oauth2_scheme_admin),
    basic: HTTPBasicCredentials = Depends(HTTPBasic(auto_error=False)),
):
    # Camino 1: Bearer JWT (api-admin reenviando el token del usuario)
    if token:
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        except JWTError:
            raise HTTPException(status_code=401, detail="Token inválido o expirado")
        if payload.get("role") != "admin":
            raise HTTPException(status_code=403, detail=f"Rol '{payload.get('role')}' no autorizado")
        return payload.get("sub")

    # Camino 2: Basic Auth (n8n u otro cliente de servicio)
    if basic:
        query = text("SELECT username, password_hash, role, is_active FROM api_users WHERE username = :u")
        with engine.connect() as conn:
            user = conn.execute(query, {"u": basic.username}).mappings().first()
        if not user or not user["is_active"] or not verify_password(basic.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Credenciales inválidas")
        if user["role"] != "admin":
            raise HTTPException(status_code=403, detail=f"Rol '{user['role']}' no autorizado")
        return user["username"]

    raise HTTPException(status_code=401, detail="Falta autenticación", headers={"WWW-Authenticate": "Bearer"})

def _verificar_roles(*roles_permitidos: str):
    def _dep(
        token: str = Depends(oauth2_scheme_admin),
        basic: HTTPBasicCredentials = Depends(HTTPBasic(auto_error=False)),
    ):
        # Camino 1: Bearer JWT (api-admin reenviando el token del usuario)
        if token:
            try:
                payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
            except JWTError:
                raise HTTPException(status_code=401, detail="Token inválido o expirado")
            if payload.get("role") not in roles_permitidos:
                raise HTTPException(status_code=403, detail=f"Rol '{payload.get('role')}' no autorizado")
            return payload.get("sub")

        # Camino 2: Basic Auth (n8n u otro cliente de servicio)
        if basic:
            query = text("SELECT username, password_hash, role, is_active FROM api_users WHERE username = :u")
            with engine.connect() as conn:
                user = conn.execute(query, {"u": basic.username}).mappings().first()
            if not user or not user["is_active"] or not verify_password(basic.password, user["password_hash"]):
                raise HTTPException(status_code=401, detail="Credenciales inválidas")
            if user["role"] not in roles_permitidos:
                raise HTTPException(status_code=403, detail=f"Rol '{user['role']}' no autorizado")
            return user["username"]

        raise HTTPException(status_code=401, detail="Falta autenticación", headers={"WWW-Authenticate": "Bearer"})
    return _dep


verificar_admin = _verificar_roles("admin")
verificar_admin_o_revisor = _verificar_roles("admin", "revisor")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def cargar_modelo_tipo():

    global modelo, mapa_ids, version_modelo

    query = text("""
        SELECT archivo
        FROM models
        WHERE activo = true AND tipo = 'padtypes'
        ORDER BY fecha_entrenamiento DESC
        LIMIT 1
    """)
    
    try :
        with engine.connect() as conn:
            result = conn.execute(query)
            modelo_activo = result.mappings().first()
    except Exception as e:
        logger.error(f"Error consultando el modelo activo: {e}")
        raise Exception("Error al cargar el modelo")

    if not modelo_activo:
        raise Exception("No hay modelo activo en la base de datos")
    
    ruta_modelo = os.path.join(MODELS_DIR, modelo_activo["archivo"])

    if not os.path.exists(ruta_modelo):
        raise Exception("Modelo no encontrado: " + ruta_modelo)

    datos_modelo = joblib.load(ruta_modelo)

    modelo = datos_modelo["modelo"]
    mapa_ids = datos_modelo["mapa_ids"]
    version_modelo = datos_modelo["version"]

    logger.info(f"Modelo cargado: {ruta_modelo}")

def cargar_modelo_categoria():

    global modelo_categoria, version_categoria, embedder_categoria

    query = text("""
        SELECT archivo FROM models
        WHERE activo = true AND tipo = 'categoria'
        ORDER BY fecha_entrenamiento DESC
        LIMIT 1
    """)

    try:
        with engine.connect() as conn:
            activo = conn.execute(query).mappings().first()
    except Exception as e:
        logger.error(f"Error consultando modelo categoría: {e}")
        raise Exception("Error al cargar modelo de categoría")

    if not activo:
        raise Exception("No hay modelo de categoría activo en la base de datos")

    ruta = os.path.join(MODELS_DIR, activo["archivo"])

    if not os.path.exists(ruta):
        raise Exception(f"Modelo de categoría no encontrado: {ruta}")

    datos                = joblib.load(ruta)
    device               = "cuda" if torch.cuda.is_available() else "cpu"
    embedder_categoria   = SentenceTransformer(datos["embedding_model_name"]).to(device)
    datos["_device"]     = device
    modelo_categoria     = datos
    version_categoria    = datos["version"]

    logger.info(f"Modelo categoría cargado: {ruta} — v{version_categoria}")
 
def cargar_modelo_subcategoria():

    global modelo_subcategoria, version_subcategoria, embedder_subcategoria

    query = text("""
        SELECT archivo FROM models
        WHERE activo = true AND tipo = 'subcategoria'
        ORDER BY fecha_entrenamiento DESC
        LIMIT 1
    """)

    try:
        with engine.connect() as conn:
            activo = conn.execute(query).mappings().first()
    except Exception as e:
        logger.error(f"Error consultando modelo subcategoría: {e}")
        raise Exception("Error al cargar modelo de subcategoría")

    if not activo:
        raise Exception("No hay modelo de subcategoría activo en la base de datos")

    ruta = os.path.join(MODELS_DIR, activo["archivo"])

    if not os.path.exists(ruta):
        raise Exception(f"Modelo de subcategoría no encontrado: {ruta}")

    datos                  = joblib.load(ruta)
    device                 = "cuda" if torch.cuda.is_available() else "cpu"
    embedder_subcategoria  = SentenceTransformer(datos["embedding_model_name"]).to(device)
    datos["_device"]       = device
    modelo_subcategoria    = datos
    version_subcategoria   = datos["version"]

    logger.info(f"Modelo subcategoría cargado: {ruta} — v{version_subcategoria}")

def cargar_modelo_grupo():

    global modelo_grupo, version_grupo, embedder_grupo

    query = text("""
        SELECT archivo FROM models
        WHERE activo = true AND tipo = 'grupo'
        ORDER BY fecha_entrenamiento DESC
        LIMIT 1
    """)

    try:
        with engine.connect() as conn:
            activo = conn.execute(query).mappings().first()
    except Exception as e:
        logger.error(f"Error consultando modelo grupo: {e}")
        raise Exception("Error al cargar modelo de grupo")

    if not activo:
        raise Exception("No hay modelo de grupo activo en la base de datos")

    ruta = os.path.join(MODELS_DIR, activo["archivo"])

    if not os.path.exists(ruta):
        raise Exception(f"Modelo de grupo no encontrado: {ruta}")

    datos            = joblib.load(ruta)
    device           = "cuda" if torch.cuda.is_available() else "cpu"
    embedder_grupo   = SentenceTransformer(datos["embedding_model_name"]).to(device)
    datos["_device"] = device
    modelo_grupo     = datos
    version_grupo    = datos["version"]

    logger.info(f"Modelo grupo cargado: {ruta} — v{version_grupo}")

def cargar_threshold_desde_db():
    global THRESHOLD
    query = text("SELECT valor FROM ml_config WHERE clave = 'confidence_threshold'")
    try:
        with engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        if row:
            THRESHOLD = float(row["valor"])
            logger.info(f"Threshold cargado desde DB: {THRESHOLD}")
    except Exception as e:
        logger.error(f"No se pudo cargar threshold desde DB, usando default: {e}")
 
# Cargar al arranque
cargar_modelo_categoria()
cargar_modelo_subcategoria()
cargar_modelo_tipo()
try:
    cargar_modelo_grupo()
except Exception as e:
    logger.warning(f"Modelo de grupo no cargado (la API sigue sin predicción de grupo): {e}")
cargar_threshold_desde_db()

# mapa de categorias
DATA_DIR   = os.path.join(BASE_DIR, "data")
BACKUP_DIR = os.path.join(DATA_DIR, "_backups")
TRASH_DIR  = os.path.join(DATA_DIR, "_papelera")

MAPA_NOMBRE_A_ID: dict = {}

def cargar_mapa_categorias():
    """Recarga MAPA_NOMBRE_A_ID desde data/categorias-activas.csv (in place)."""
    ruta = os.path.join(DATA_DIR, "categorias-activas.csv")
    MAPA_NOMBRE_A_ID.clear()
    if not os.path.exists(ruta):
        logger.warning("categorias-activas.csv no existe; MAPA_NOMBRE_A_ID vacío")
        return
    df = pd.read_csv(ruta, sep=";", encoding="utf-8-sig")
    MAPA_NOMBRE_A_ID.update(dict(zip(df["name"], df["id"])))

cargar_mapa_categorias()

MAPA_GRUPO_NOMBRE_A_ID: dict = {}

def cargar_mapa_grupos():
    ruta = os.path.join(DATA_DIR, "grupos-activos.csv")
    MAPA_GRUPO_NOMBRE_A_ID.clear()
    if not os.path.exists(ruta):
        logger.warning("grupos-activos.csv no existe; MAPA_GRUPO_NOMBRE_A_ID vacío")
        return
    df = pd.read_csv(ruta, sep=";", encoding="utf-8-sig", dtype=str)
    df.columns = df.columns.str.strip()
    MAPA_GRUPO_NOMBRE_A_ID.update(
        dict(zip(df["Group_name"].str.strip(), df["Group_id"].str.strip()))
    )

cargar_mapa_grupos()

# ============================================================
# Administración de datasets CSV (carpeta data/)
# ============================================================

MAX_CSV_BYTES = 5 * 1024 * 1024

DATASETS = {
    "categorias-activas": {
        "archivo": "categorias-activas.csv",
        "sep": ";",
        "estructura": "exacta",
        "columnas": None,                    # sin fallback: se compara con el archivo actual
        "requeridas": ["name", "id"],
        "unicas": ["name", "id"],
        "aplicacion": "inmediata",
    },
    "clientes": {
        "archivo": "clientes.csv",
        "sep": ";",
        "estructura": "exacta",
        "columnas": ["id", "name"],          # fallback si el archivo no existe
        "requeridas": ["id", "name"],
        "unicas": ["id", "name"],
        "aplicacion": "reentrenamiento",
    },
    "clientes-categorias": {
        "archivo": "clientes-categorias.csv",
        "sep": ",",
        "estructura": "ancha",
        "requeridas": ["customerId", "customerName"],
        "patron_extra": r"^categories/\d+/(id|name)$",
        "unicas": ["customerId"],
        "aplicacion": "reentrenamiento",
    },
    "grupos-activos": {
        "archivo": "grupos-activos.csv",
        "sep": ";",
        "estructura": "exacta",
        "columnas": ["Group_id", "Group_name"],  # fallback si el archivo no existe
        "requeridas": ["Group_id", "Group_name"],
        "unicas": ["Group_id", "Group_name"],
        "aplicacion": "inmediata",
    }
}


def _dataset_cfg(key: str):
    cfg = DATASETS.get(key)
    if not cfg:
        raise HTTPException(status_code=404, detail=f"Dataset '{key}' no reconocido")
    return cfg, os.path.join(DATA_DIR, cfg["archivo"])


def _leer_dataset(ruta: str, sep: str, **kw) -> pd.DataFrame:
    return pd.read_csv(ruta, sep=sep, dtype=str, keep_default_na=False,
                       encoding="utf-8-sig", **kw)


def _validar_csv_subido(cfg: dict, ruta_actual: str, raw: bytes):
    try:
        texto = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "El archivo debe estar codificado en UTF-8")

    try:
        df = pd.read_csv(io.StringIO(texto), sep=cfg["sep"], dtype=str, keep_default_na=False)
    except Exception as e:
        raise HTTPException(400, f"CSV inválido: {e}")

    if df.empty:
        raise HTTPException(400, "El CSV no tiene filas")

    df.columns = [c.strip() for c in df.columns]
    cols = list(df.columns)

    # --- estructura ---
    if cfg["estructura"] == "exacta":
        esperadas = None
        if os.path.exists(ruta_actual):
            esperadas = [c.strip() for c in
                         pd.read_csv(ruta_actual, sep=cfg["sep"], nrows=0, encoding="utf-8-sig").columns]
        elif cfg.get("columnas"):
            esperadas = cfg["columnas"]
        if esperadas and cols != esperadas:
            raise HTTPException(400, {"error": "La estructura no coincide",
                                      "esperadas": esperadas, "recibidas": cols})
    else:  # ancha
        patron = re.compile(cfg["patron_extra"])
        extras_invalidas = [c for c in cols if c not in cfg["requeridas"] and not patron.match(c)]
        if extras_invalidas:
            raise HTTPException(400, {"error": "Columnas no permitidas",
                                      "columnas": extras_invalidas})
        ids = {m.group(1) for c in cols if (m := re.match(r"^categories/(\d+)/id$", c))}
        nombres = {m.group(1) for c in cols if (m := re.match(r"^categories/(\d+)/name$", c))}
        if ids != nombres:
            raise HTTPException(400, {"error": "Cada categories/N/id necesita su categories/N/name",
                                      "columnas": sorted(ids ^ nombres, key=int)})

    faltantes = [c for c in cfg["requeridas"] if c not in cols]
    if faltantes:
        raise HTTPException(400, f"Faltan columnas requeridas: {faltantes}")

    # --- contenido ---
    for c in cfg["requeridas"]:
        if (df[c].str.strip() == "").any():
            raise HTTPException(400, f"La columna '{c}' tiene valores vacíos")

    advertencias = []
    for c in cfg.get("unicas", []):
        dup = df[c][df[c].duplicated()].unique().tolist()
        if dup:
            advertencias.append(f"Valores duplicados en '{c}': {dup[:10]}")

    return texto, df, advertencias


@app.get("/datasets")
def listar_datasets(username: str = Depends(verificar_admin_o_revisor)):
    resultado = []
    for key, cfg in DATASETS.items():
        ruta = os.path.join(DATA_DIR, cfg["archivo"])
        item = {"key": key, "archivo": cfg["archivo"],
                "existe": os.path.exists(ruta), "aplicacion": cfg["aplicacion"]}
        if item["existe"]:
            try:
                df = _leer_dataset(ruta, cfg["sep"])
                item.update({"filas": len(df), "columnas": list(df.columns)})
            except Exception as e:
                item["error_lectura"] = str(e)
            stat = os.stat(ruta)
            item["tamano_bytes"] = stat.st_size
            item["modificado"] = datetime.fromtimestamp(stat.st_mtime).isoformat()
        resultado.append(item)
    return {"datasets": resultado}


@app.get("/datasets/{key}/preview")
def preview_dataset(key: str, limit: int = 100, offset: int = 0,
                    username: str = Depends(verificar_admin_o_revisor)):
    cfg, ruta = _dataset_cfg(key)
    if not os.path.exists(ruta):
        raise HTTPException(404, "El archivo no existe")
    limit = max(1, min(limit, 500))
    offset = max(0, offset)
    df = _leer_dataset(ruta, cfg["sep"])
    pagina = df.iloc[offset:offset + limit]

    if cfg["estructura"] == "ancha":
        indices = sorted(int(m.group(1)) for c in df.columns
                         if (m := re.match(r"^categories/(\d+)/name$", c)))
        base = cfg["requeridas"]
        filas = []
        for _, fila in pagina.iterrows():
            cats = [fila[f"categories/{n}/name"] for n in indices
                    if fila[f"categories/{n}/name"].strip()]
            filas.append({**{c: fila[c] for c in base}, "categorias": cats})
        columnas = base + ["categorias"]
    else:
        columnas = list(df.columns)
        filas = pagina.to_dict("records")

    return {"key": key, "total": len(df), "offset": offset, "limit": limit,
            "columnas": columnas, "filas": filas}


@app.get("/datasets/{key}/download")
def descargar_dataset(key: str, username: str = Depends(verificar_admin_o_revisor)):
    cfg, ruta = _dataset_cfg(key)
    if not os.path.exists(ruta):
        raise HTTPException(404, "El archivo no existe")
    return FileResponse(ruta, media_type="text/csv", filename=cfg["archivo"])


@app.put("/datasets/{key}")
def reemplazar_dataset(key: str, archivo: UploadFile = File(...),
                       username: str = Depends(verificar_admin)):
    cfg, ruta = _dataset_cfg(key)

    raw = archivo.file.read(MAX_CSV_BYTES + 1)
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(413, f"El archivo supera {MAX_CSV_BYTES // (1024*1024)} MB")

    texto, df, advertencias = _validar_csv_subido(cfg, ruta, raw)

    os.makedirs(BACKUP_DIR, exist_ok=True)
    backup_path = None
    if os.path.exists(ruta):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = os.path.join(BACKUP_DIR, f"{os.path.splitext(cfg['archivo'])[0]}.{ts}.csv")
        shutil.copy2(ruta, backup_path)

    tmp = ruta + ".tmp"
    with open(tmp, "wb") as f:
        f.write(texto.encode("utf-8"))     
    os.replace(tmp, ruta)     

    if key == "categorias-activas":
        try:
            cargar_mapa_categorias()
        except Exception as e:
            if backup_path:                 # rollback
                shutil.copy2(backup_path, ruta)
                cargar_mapa_categorias()
            raise HTTPException(500, f"No se pudo aplicar el dataset, se restauró el anterior: {e}")

    logger.info(f"[datasets] {key} reemplazado por {username} ({len(df)} filas)")
    return {
        "status": "dataset reemplazado", "key": key, "filas": len(df),
        "backup": os.path.basename(backup_path) if backup_path else None,
        "advertencias": advertencias,
        "aplicacion": cfg["aplicacion"],
    }


@app.delete("/datasets/{key}")
def eliminar_dataset(key: str, username: str = Depends(verificar_admin)):
    cfg, ruta = _dataset_cfg(key)
    if not os.path.exists(ruta):
        raise HTTPException(404, "El archivo no existe")

    os.makedirs(TRASH_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    destino = os.path.join(TRASH_DIR, f"{os.path.splitext(cfg['archivo'])[0]}.{ts}.csv")
    shutil.move(ruta, destino)               # papelera, no borrado definitivo

    if key == "categorias-activas":
        cargar_mapa_categorias()

    logger.warning(f"[datasets] {key} eliminado por {username} -> {os.path.basename(destino)}")
    return {"status": "dataset eliminado", "key": key,
            "papelera": os.path.basename(destino)}

# limpiar texto

def limpiar_texto(texto):

    if not texto:
        return ""

    texto = texto.lower()
    texto = texto.replace("\n", " ")
    texto = unidecode(texto)
    texto = re.sub(r"[^a-zA-Z0-9 ]", " ", texto)
    texto = re.sub(r"\s+", " ", texto)

    return texto.strip()

# ============================================================
# Persistencia de predicciones (tabla central `predicciones`)
# ============================================================

def _revision_inicial(confianza: float) -> str:
    """Toda predicción se registra. Si pasa el confidence_threshold
    no necesita revisión humana ('NA'); si no lo pasa, queda
    'pendiente' hasta que alguien la confirme o corrija."""
    return "pendiente" if confianza < THRESHOLD else "NA"


def registrar_prediccion(
    ticket_id: str,
    code: str | None = None,
    titulo: str | None = None,
    descripcion: str | None = None,
    client_id: str | None = None,
    cliente_nombre: str | None = None,
    tipo: dict | None = None,          # {"valor","id","confianza","modelo_version"}
    categoria: dict | None = None,
    subcategoria: dict | None = None,
    grupo: dict | None = None,
):
    """
    Upsert de la fila de predicciones para un ticket. Solo se
    escriben las dimensiones que se pasen (no None); las demás
    conservan su valor anterior gracias al COALESCE. Se llama
    SIEMPRE que se predice algo, sin importar la confianza.
    """

    params = {
        "id": ticket_id, "code": code, "titulo": titulo, "descripcion": descripcion,
        "client_id": client_id, "cliente_nombre": cliente_nombre,

        "tipo_valor": tipo["valor"] if tipo else None,
        "tipo_id": tipo["id"] if tipo else None,
        "tipo_confianza": tipo["confianza"] if tipo else None,
        "tipo_modelo_version": tipo["modelo_version"] if tipo else None,
        "tipo_revision": _revision_inicial(tipo["confianza"]) if tipo else None,

        "categoria_valor": categoria["valor"] if categoria else None,
        "categoria_id": categoria["id"] if categoria else None,
        "categoria_confianza": categoria["confianza"] if categoria else None,
        "categoria_modelo_version": categoria["modelo_version"] if categoria else None,
        "categoria_revision": _revision_inicial(categoria["confianza"]) if categoria else None,

        "subcategoria_valor": subcategoria["valor"] if subcategoria else None,
        "subcategoria_id": subcategoria["id"] if subcategoria else None,
        "subcategoria_confianza": subcategoria["confianza"] if subcategoria else None,
        "subcategoria_modelo_version": subcategoria["modelo_version"] if subcategoria else None,
        "subcategoria_revision": _revision_inicial(subcategoria["confianza"]) if subcategoria else None,

        "grupo_valor": grupo["valor"] if grupo else None,
        "grupo_id": grupo["id"] if grupo else None,
        "grupo_confianza": grupo["confianza"] if grupo else None,
        "grupo_modelo_version": grupo["modelo_version"] if grupo else None,
        "grupo_revision": _revision_inicial(grupo["confianza"]) if grupo else None,
    }

    query = text("""
        INSERT INTO predicciones (
            id, code, incident_title, description, client_id, cliente_nombre,
            tipo_predicho, tipo_id_predicho, tipo_confianza, tipo_modelo_version, tipo_revision,
            categoria_predicha, categoria_id_predicha, categoria_confianza, categoria_modelo_version, categoria_revision,
            subcategoria_predicha, subcategoria_id_predicha, subcategoria_confianza, subcategoria_modelo_version, subcategoria_revision,
            grupo_predicho, grupo_id_predicho, grupo_confianza, grupo_modelo_version, grupo_revision,
            fecha_creacion, fecha_actualizacion
        )
        VALUES (
            :id, :code, :titulo, :descripcion, :client_id, :cliente_nombre,
            :tipo_valor, :tipo_id, :tipo_confianza, :tipo_modelo_version, :tipo_revision,
            :categoria_valor, :categoria_id, :categoria_confianza, :categoria_modelo_version, :categoria_revision,
            :subcategoria_valor, :subcategoria_id, :subcategoria_confianza, :subcategoria_modelo_version, :subcategoria_revision,
            :grupo_valor, :grupo_id, :grupo_confianza, :grupo_modelo_version, :grupo_revision,
            NOW(), NOW()
        )
        ON CONFLICT (id) DO UPDATE SET
            code                = COALESCE(EXCLUDED.code, predicciones.code),
            incident_title      = COALESCE(EXCLUDED.incident_title, predicciones.incident_title),
            description         = COALESCE(EXCLUDED.description, predicciones.description),
            client_id           = COALESCE(EXCLUDED.client_id, predicciones.client_id),
            cliente_nombre      = COALESCE(EXCLUDED.cliente_nombre, predicciones.cliente_nombre),

            tipo_predicho        = COALESCE(EXCLUDED.tipo_predicho, predicciones.tipo_predicho),
            tipo_id_predicho      = COALESCE(EXCLUDED.tipo_id_predicho, predicciones.tipo_id_predicho),
            tipo_confianza        = COALESCE(EXCLUDED.tipo_confianza, predicciones.tipo_confianza),
            tipo_modelo_version   = COALESCE(EXCLUDED.tipo_modelo_version, predicciones.tipo_modelo_version),
            tipo_revision         = COALESCE(EXCLUDED.tipo_revision, predicciones.tipo_revision),

            categoria_predicha         = COALESCE(EXCLUDED.categoria_predicha, predicciones.categoria_predicha),
            categoria_id_predicha      = COALESCE(EXCLUDED.categoria_id_predicha, predicciones.categoria_id_predicha),
            categoria_confianza        = COALESCE(EXCLUDED.categoria_confianza, predicciones.categoria_confianza),
            categoria_modelo_version   = COALESCE(EXCLUDED.categoria_modelo_version, predicciones.categoria_modelo_version),
            categoria_revision         = COALESCE(EXCLUDED.categoria_revision, predicciones.categoria_revision),

            subcategoria_predicha        = COALESCE(EXCLUDED.subcategoria_predicha, predicciones.subcategoria_predicha),
            subcategoria_id_predicha     = COALESCE(EXCLUDED.subcategoria_id_predicha, predicciones.subcategoria_id_predicha),
            subcategoria_confianza       = COALESCE(EXCLUDED.subcategoria_confianza, predicciones.subcategoria_confianza),
            subcategoria_modelo_version  = COALESCE(EXCLUDED.subcategoria_modelo_version, predicciones.subcategoria_modelo_version),
            subcategoria_revision        = COALESCE(EXCLUDED.subcategoria_revision, predicciones.subcategoria_revision),

            grupo_predicho        = COALESCE(EXCLUDED.grupo_predicho, predicciones.grupo_predicho),
            grupo_id_predicho     = COALESCE(EXCLUDED.grupo_id_predicho, predicciones.grupo_id_predicho),
            grupo_confianza       = COALESCE(EXCLUDED.grupo_confianza, predicciones.grupo_confianza),
            grupo_modelo_version  = COALESCE(EXCLUDED.grupo_modelo_version, predicciones.grupo_modelo_version),
            grupo_revision        = COALESCE(EXCLUDED.grupo_revision, predicciones.grupo_revision),

            fecha_actualizacion = NOW()
    """)

    try:
        with engine.connect() as conn:
            conn.execute(query, params)
            conn.commit()
        logger.info(f"[predicciones] upsert ticket={ticket_id}")
    except Exception as e:
        logger.error(f"Error en registrar_prediccion: {e}")


def _guardar_correccion(
    conn, prediccion_id: str, campo: str,
    valor_original, valor_id_original,
    valor_corregido, valor_id_corregido,
    accion: str, revisor_username: str | None = None
):
    """
    Guarda (o actualiza) la revisión humana de un campo de una
    predicción en `correcciones`, y refleja el nuevo estado en
    predicciones.<campo>_revision. Estas filas son las que luego
    arman los datasets de reentrenamiento (filtrando por campo y
    used_for_training=false).
    """
    revisor_id = None
    if revisor_username:
        row = conn.execute(
            text("SELECT id FROM api_users WHERE username = :u"),
            {"u": revisor_username}
        ).mappings().first()
        revisor_id = row["id"] if row else None

    query = text("""
        INSERT INTO correcciones (
            prediccion_id, campo, valor_original, valor_id_original,
            valor_corregido, valor_id_corregido, accion, revisor_id, fecha_revision
        )
        VALUES (
            :prediccion_id, :campo, :valor_original, :valor_id_original,
            :valor_corregido, :valor_id_corregido, :accion, :revisor_id, NOW()
        )
        ON CONFLICT (prediccion_id, campo) DO UPDATE SET
            valor_corregido    = EXCLUDED.valor_corregido,
            valor_id_corregido = EXCLUDED.valor_id_corregido,
            accion             = EXCLUDED.accion,
            revisor_id         = EXCLUDED.revisor_id,
            fecha_revision     = NOW()
    """)
    conn.execute(query, {
        "prediccion_id": prediccion_id, "campo": campo,
        "valor_original": valor_original, "valor_id_original": valor_id_original,
        "valor_corregido": valor_corregido, "valor_id_corregido": valor_id_corregido,
        "accion": accion, "revisor_id": revisor_id
    })

    conn.execute(
        text(f"UPDATE predicciones SET {campo}_revision = :accion, fecha_actualizacion = NOW() WHERE id = :id"),
        {"accion": accion, "id": prediccion_id}
    )

def _ejecutar_entrenamiento_background(job_id: str, script: str, cwd: str | None = None):
    """
    Corre el script de entrenamiento en background y actualiza
    training_jobs cuando termina (exito o error).
    """

    proceso = subprocess.run(
        ["python", script],
        cwd=cwd or CATEGORY_SCRIPTS_DIR,
        capture_output=True,
        text=True
    )

    estado = "completado" if proceso.returncode == 0 else "error"

    update_query = text("""
        UPDATE training_jobs
        SET estado = :estado,
            fin = :fin,
            returncode = :returncode,
            stdout = :stdout,
            stderr = :stderr
        WHERE id = :id
    """)

    try:
        with engine.begin() as conn:
            conn.execute(update_query, {
                "id": job_id,
                "estado": estado,
                "fin": datetime.now(),
                "returncode": proceso.returncode,
                "stdout": proceso.stdout,
                "stderr": proceso.stderr
            })
    except Exception as e:
        logger.error(f"No se pudo actualizar training_jobs para {job_id}: {e}")


def _iniciar_entrenamiento(tipo: str, script: str, background_tasks: BackgroundTasks, cwd: str | None = None):

    job_id = str(uuid.uuid4())

    insert_query = text("""
        INSERT INTO training_jobs (id, tipo, estado, script, inicio)
        VALUES (:id, :tipo, 'en_progreso', :script, :inicio)
    """)

    with engine.begin() as conn:
        conn.execute(insert_query, {
            "id": job_id,
            "tipo": tipo,
            "script": script,
            "inicio": datetime.now()
        })

    background_tasks.add_task(_ejecutar_entrenamiento_background, job_id, script, cwd)

    return job_id

def _predecir_con_filtro(
    embedder,
    datos_modelo: dict,
    texto: str,
    indices_validos: list
) -> list:
    """
    Genera embedding, filtra probabilidades por índices válidos,
    renormaliza y devuelve top 3.
    """
    device        = datos_modelo["_device"]
    clf           = datos_modelo["classifier"]
    le            = datos_modelo["label_encoder"]

    embedding     = embedder.encode([texto], device=device, convert_to_numpy=True)
    proba_global  = clf.predict_proba(embedding)[0]

    proba_filtrada = np.zeros(len(proba_global))
    proba_filtrada[indices_validos] = proba_global[indices_validos]

    if proba_filtrada.sum() > 0:
        proba_filtrada /= proba_filtrada.sum()
    else:
        proba_filtrada = proba_global   # fallback sin filtro

    top_indices = proba_filtrada.argsort()[::-1][:3]
    categorias  = le.inverse_transform(top_indices)

    return [
        {"nombre": cat, "probabilidad": round(float(proba_filtrada[i]), 4)}
        for cat, i in zip(categorias, top_indices)
    ]

def _grupo_id(nombre: str) -> str:
    """UUID del grupo: primero el mapa del .pkl, luego el CSV, y '/' si no se encuentra."""
    if modelo_grupo is not None:
        gid = modelo_grupo.get("mapa_grupo_nombre_id", {}).get(nombre)
        if gid:
            return gid
    return MAPA_GRUPO_NOMBRE_A_ID.get(nombre, "/")


def predecir_grupo(cliente_nombre: str, tipo_nombre: str, categoria_nombre: str,
                   subcat_nombre: str, titulo: str | None) -> dict:

    vacio = {"valor": "/", "id": "/", "confianza": 0.0, "top": []}

    if modelo_grupo is None or cliente_nombre == "/" or categoria_nombre == "/":
        return vacio

    subcat = subcat_nombre if subcat_nombre and subcat_nombre != "/" else "SIN_SUBCATEGORIA"
    prefijo = f"[{cliente_nombre}][{tipo_nombre}][{categoria_nombre}][{subcat}]"

    if modelo_grupo.get("usar_titulo", True):
        texto = f"{prefijo} {limpiar_texto(titulo or '')}"
    else:
        texto = prefijo
    texto = texto.strip()[:1200]

    le = modelo_grupo["label_encoder"]

    permitidos = set(modelo_grupo["mapa_cliente_grupos"].get(cliente_nombre, {}).keys())
    if not permitidos:
        permitidos = set(modelo_grupo["mapa_padre_grupos"].get(categoria_nombre, {}).keys())

    indices_validos = [i for i, cls in enumerate(le.classes_) if cls in permitidos]
    if not indices_validos:                      # sin historial: sin filtro
        indices_validos = list(range(len(le.classes_)))

    top = _predecir_con_filtro(embedder_grupo, modelo_grupo, texto, indices_validos)

    return {
        "valor":     top[0]["nombre"],
        "id":        _grupo_id(top[0]["nombre"]),
        "confianza": top[0]["probabilidad"],
        # "top":       top,
    }

def registrar_baja_confianza_categoria(
    ticket_id, titulo, descripcion,
    client_id, cliente_nombre,
    categoria_predicha, categoria_id,
    confianza, tipo_modelo
):
    query = text("""
        INSERT INTO categoria_feedback (
            id, incident_title, description,
            client_id, cliente_nombre,
            categoria_predicha, categoria_id_predicha,
            confianza, tipo_modelo, fecha,
            ml_revision, used_for_training, categoria_id_corregida
        )
        VALUES (
            :id, :titulo, :descripcion,
            :client_id, :cliente_nombre,
            :categoria_predicha, :categoria_id,
            :confianza, :tipo_modelo, :fecha,
            'pendiente', false, NULL
        )
        ON CONFLICT (id, tipo_modelo) DO NOTHING
    """)

    try:
        with engine.connect() as conn:
            conn.execute(query, {
                "id":                 ticket_id,
                "titulo":             titulo,
                "descripcion":        descripcion,
                "client_id":          client_id,
                "cliente_nombre":     cliente_nombre,
                "categoria_predicha": categoria_predicha,
                "categoria_id":       categoria_id,
                "confianza":          confianza,
                "tipo_modelo":        tipo_modelo,
                "fecha":              datetime.now()
            })
            conn.commit()
            logger.info(f"[{tipo_modelo}] Baja confianza: {ticket_id} → {categoria_predicha} ({confianza:.2f})")
            # upsert_resumen_feedback(ticket_id, titulo, descripcion, tipo_modelo, categoria_predicha, categoria_id, confianza)
    except Exception as e:
        logger.error(f"Error insertando categoria_feedback: {e}")

# endpoint probar salud del sistema

@app.get("/health")
def health_check():

    resultado = {
        "api":                  "ok",
        "model_padtypes":       modelo is not None,
        "model_categoria":      modelo_categoria is not None,
        "model_subcategoria":   modelo_subcategoria is not None,
        "model_grupo":          modelo_grupo is not None,
        "version_padtypes":     version_modelo,
        "version_categoria":    version_categoria,
        "version_subcategoria": version_subcategoria,
        "version_grupo":        version_grupo
    }

    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        resultado["database"] = "ok"
    except:
        resultado["database"] = "error"

    return resultado
class ConfigValor(BaseModel):
    valor: str

@app.get("/config/{clave}")
def obtener_config(clave: str, username: str = Depends(autenticar_usuario)):
    query = text("SELECT valor, actualizado_en FROM ml_config WHERE clave = :clave")
    with engine.connect() as conn:
        row = conn.execute(query, {"clave": clave}).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail=f"No existe la clave '{clave}' en ml_config")

    return {"clave": clave, "valor": row.valor, "actualizado_en": row.actualizado_en}


@app.put("/config/{clave}")
def actualizar_config(clave: str, payload: ConfigValor, username: str = Depends(autenticar_usuario)):
    update_query = text("""
        UPDATE ml_config
        SET valor = :valor, actualizado_en = now()
        WHERE clave = :clave
    """)

    with engine.connect() as conn:
        result = conn.execute(update_query, {"clave": clave, "valor": payload.valor})
        conn.commit()

        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"No existe la clave '{clave}' en ml_config")

    return {"clave": clave, "valor": payload.valor}

@app.post("/predict")

def predecir_tipo(ticket: Ticket, username: str = Depends(autenticar_usuario)):

    texto = limpiar_texto(ticket.titulo or "") + " " + limpiar_texto(ticket.descripcion or "")

    if texto.strip() == "":
        return {
            "id": ticket.id,
            "categoria": "Otros",
            "confianza": 0
        }

    categoria = modelo.predict([texto])[0]

    probabilidades = modelo.predict_proba([texto])[0]

    confianza = float(max(probabilidades))

    tipo_id = mapa_ids[categoria]

    clases = modelo.classes_

    registrar_prediccion(
        ticket_id=ticket.id, code=ticket.code, titulo=ticket.titulo, descripcion=ticket.descripcion,
        tipo={"valor": categoria, "id": tipo_id, "confianza": confianza, "modelo_version": version_modelo}
    )

    return {
        "code": ticket.code,
        "id": ticket.id,
        "titulo": ticket.titulo,
        "descripcion": ticket.descripcion,
        "categoria": categoria,
        "tipo_id": tipo_id,
        "confianza": confianza,
        "modelo_version": version_modelo
    }

# enpoint de prediccion completa con registros de baja confianza

@app.post("/predict/completo")
def predecir_ticket_completo(ticket: TicketCompleto, username: str = Depends(autenticar_usuario)):

    # ---------- TIPO ----------
    texto_tipo = limpiar_texto(ticket.titulo or "") + " " + limpiar_texto(ticket.descripcion or "")

    tipo_nombre, tipo_id, tipo_confianza = "Otros", mapa_ids.get("Otros"), 0.0
    if texto_tipo.strip():
        tipo_nombre    = modelo.predict([texto_tipo])[0]
        probabilidades = modelo.predict_proba([texto_tipo])[0]
        tipo_confianza = float(max(probabilidades))
        tipo_id        = mapa_ids[tipo_nombre]

    # ---------- CATEGORÍA ----------
    cliente_nombre = modelo_categoria["mapa_clientes"].get(ticket.client_id.upper(), "/")
    categoria_nombre, categoria_id, categoria_confianza = "/", "/", 0.0

    if cliente_nombre != "/":
        cats_cliente = modelo_categoria["mapa_cliente_categorias"].get(cliente_nombre, [])
        if cats_cliente:
            le_cat              = modelo_categoria["label_encoder"]
            indices_validos_cat = [i for i, cls in enumerate(le_cat.classes_) if cls in cats_cliente]

            titulo_limpio = limpiar_texto(ticket.titulo or "")
            desc_limpia   = limpiar_texto(ticket.descripcion or "")
            texto_cat = f"[{cliente_nombre}] {titulo_limpio} {titulo_limpio} {titulo_limpio} {desc_limpia}".strip()[:1200]

            if texto_cat.strip():
                top_cat              = _predecir_con_filtro(embedder_categoria, modelo_categoria, texto_cat, indices_validos_cat)
                categoria_nombre     = top_cat[0]["nombre"]
                categoria_confianza  = top_cat[0]["probabilidad"]
                categoria_id         = MAPA_NOMBRE_A_ID.get(categoria_nombre, "/")

    # ---------- SUBCATEGORÍA ----------
    subcat_nombre, subcategoria_id, subcat_confianza = "", "", 0.0

    if categoria_nombre != "/":
        clave   = (cliente_nombre, categoria_nombre)
        subcats = modelo_subcategoria["mapa_padre_subcategorias"].get(clave, [])
        if not subcats:
            subcats = modelo_subcategoria["mapa_solo_padre_subcats"].get(categoria_nombre, [])

        if subcats:
            le_sub              = modelo_subcategoria["label_encoder"]
            indices_validos_sub = [i for i, cls in enumerate(le_sub.classes_) if cls in subcats]

            titulo_limpio = limpiar_texto(ticket.titulo or "")
            desc_limpia   = limpiar_texto(ticket.descripcion or "")
            texto_sub = (
                f"[{cliente_nombre}][{categoria_nombre}] "
                f"{titulo_limpio} {titulo_limpio} {titulo_limpio} {desc_limpia}"
            ).strip()[:1200]

            if texto_sub.strip():
                top_sub          = _predecir_con_filtro(embedder_subcategoria, modelo_subcategoria, texto_sub, indices_validos_sub)
                subcat_nombre    = top_sub[0]["nombre"]
                subcat_confianza = top_sub[0]["probabilidad"]
                subcategoria_id  = MAPA_NOMBRE_A_ID.get(subcat_nombre, "")

    # ---------- GRUPO RESOLUTOR ----------
    grupo = predecir_grupo(cliente_nombre, tipo_nombre, categoria_nombre, subcat_nombre, ticket.titulo)

    # ---------- REGISTRO: siempre, con las dimensiones juntas ----------
    registrar_prediccion(
        ticket_id=ticket.id, code=ticket.code, titulo=ticket.titulo, descripcion=ticket.descripcion,
        client_id=ticket.client_id, cliente_nombre=cliente_nombre,
        tipo={"valor": tipo_nombre, "id": tipo_id, "confianza": tipo_confianza, "modelo_version": version_modelo},
        categoria={"valor": categoria_nombre, "id": categoria_id, "confianza": categoria_confianza, "modelo_version": version_categoria},
        subcategoria={"valor": subcat_nombre, "id": subcategoria_id, "confianza": subcat_confianza, "modelo_version": version_subcategoria},
        grupo=(
            {"valor": grupo["valor"], "id": grupo["id"], "confianza": grupo["confianza"], "modelo_version": version_grupo}
            if modelo_grupo is not None else None
        ),
    )

    return {
        "code": ticket.code,
        "id":   ticket.id,
        "cliente": cliente_nombre,
        "tipo":         {"valor": tipo_nombre,      "id": tipo_id,          "confianza": tipo_confianza},
        "categoria":    {"valor": categoria_nombre, "id": categoria_id,     "confianza": categoria_confianza},
        "subcategoria": {"valor": subcat_nombre,    "id": subcategoria_id,  "confianza": subcat_confianza},
        "grupo":        {"valor": grupo["valor"],   "id": grupo["id"],      "confianza": grupo["confianza"]},
    }

# endpoint para crear dataset de entrenamiento a partir del feedback

@app.post("/build-dataset")
def build_dataset(username: str = Depends(autenticar_usuario)):

    proceso = subprocess.run(
        ["python", "build_training_dataset.py"],
        capture_output=True,
        text=True
    )

    dataset_built = "DATASET_BUILT=true" in proceso.stdout

    return {
        "status": "dataset processed",
        "dataset_built": dataset_built,
        "stdout": proceso.stdout,
        "stderr": proceso.stderr
    }

# endpoint para crear dataset para categoria y subcategoria

@app.post("/build-dataset-category")
def build_dataset_category(username: str = Depends(autenticar_usuario)):
 
    proceso = subprocess.run(
        ["python", "build_training_dataset_categoria.py"],
        cwd=CATEGORY_SCRIPTS_DIR,
        capture_output=True,
        text=True
    )
 
    dataset_built = "DATASET_BUILT=true" in proceso.stdout
 
    return {
        "status": "dataset processed",
        "dataset_built": dataset_built,
        "stdout": proceso.stdout,
        "stderr": proceso.stderr
    }

# endpoint para crear dataset de grupo

@app.post("/build-dataset-group")
def build_dataset_group(username: str = Depends(autenticar_usuario)):

    proceso = subprocess.run(
        ["python", "build_training_dataset_grupo.py"],
        cwd=GROUP_SCRIPTS_DIR,
        capture_output=True,
        text=True
    )

    dataset_built = "DATASET_BUILT=true" in proceso.stdout

    return {
        "status": "dataset processed",
        "dataset_built": dataset_built,
        "stdout": proceso.stdout,
        "stderr": proceso.stderr
    }

# endpoin para recuperar modelos

TipoModelo = Literal["padtypes", "categoria", "subcategoria"]

@app.get("/models")
def listar_modelos(
    tipo: Optional[TipoModelo] = None,
    username: str = Depends(autenticar_usuario)
):
    query = text("""
        SELECT id, nombre, version, archivo, accuracy, f1_score,
               fecha_entrenamiento, activo, tipo
        FROM models
        WHERE (:tipo IS NULL OR tipo = :tipo)
        ORDER BY tipo, fecha_entrenamiento DESC
    """)
    try:
        with engine.connect() as conn:
            rows = conn.execute(query, {"tipo": tipo}).mappings().all()
        return {"total": len(rows), "modelos": [dict(r) for r in rows]}
    except Exception as e:
        return {"error": "fallo en consulta", "detalle": str(e)}

# endpoint para ejecutar entrenamiento del modelo tipo

@app.post("/train")

def train_model(username: str = Depends(verificar_admin)):

    proceso = subprocess.run(
        ["python", "train_model.py"],
        capture_output=True,
        text=True
    )
    return {
        "status": "training executed",
        "output": proceso.stdout
    }

# endpoint para ejecutar entrenamiento de categoria (asincrono)

@app.post("/train-category")
def train_category_model(background_tasks: BackgroundTasks, username: str = Depends(verificar_admin)):

    job_id = _iniciar_entrenamiento("categoria", "train_categorymodel.py", background_tasks)

    return {
        "status": "entrenamiento iniciado",
        "tipo": "categoria",
        "job_id": job_id
    }
 
# endpoint para ejecutar entrenamiento de subcategoria (asincrono)

@app.post("/train-subcategory")
def train_subcategory_model(background_tasks: BackgroundTasks, username: str = Depends(verificar_admin)):

    job_id = _iniciar_entrenamiento("subcategoria", "train_subcategory_model.py", background_tasks)

    return {
        "status": "entrenamiento iniciado",
        "tipo": "subcategoria",
        "job_id": job_id
    }

@app.post("/train-group")
def train_group_model(background_tasks: BackgroundTasks, username: str = Depends(verificar_admin)):

    job_id = _iniciar_entrenamiento("grupo", "train_group_model.py", background_tasks, cwd=GROUP_SCRIPTS_DIR)

    return {
        "status": "entrenamiento iniciado",
        "tipo": "grupo",
        "job_id": job_id
    }

@app.get("/train-status/{job_id}")
def train_status(job_id: str, username: str = Depends(autenticar_usuario)):

    query = text("""
        SELECT id, tipo, estado, script, inicio, fin, returncode, stdout, stderr
        FROM training_jobs
        WHERE id = :id
    """)

    with engine.connect() as conn:
        result = conn.execute(query, {"id": job_id})
        job = result.mappings().first()

    if not job:
        raise HTTPException(status_code=404, detail="job_id no encontrado")

    return dict(job)

# endpoint para ejecutar evaluación del modelo tipo
 
@app.post("/evaluate")
def evaluate_model(username: str = Depends(autenticar_usuario)):
 
    query = text("""
        SELECT accuracy, f1_score
        FROM models
        WHERE activo = true AND tipo = 'padtypes'
        ORDER BY fecha_entrenamiento DESC
        LIMIT 1
    """)
 
    modelo_activo = None
 
    try:
        with engine.connect() as conn:
            result = conn.execute(query)
            modelo_activo = result.mappings().first()
    except Exception as e:
        logger.error(f"Error consultando el modelo activo: {e}")
 
    accuracy_actual = modelo_activo["accuracy"] if modelo_activo else None
    f1_actual = modelo_activo["f1_score"] if modelo_activo else None
 
    proceso = subprocess.run(
        [
            "python",
            "evaluate_model.py",
            str(accuracy_actual),
            str(f1_actual)
        ],
        capture_output=True,
        text=True
    )
 
    try:
        output_lines = proceso.stdout.strip().split("\n")
        json_line = output_lines[-1]
        data = json.loads(json_line)
    except Exception as e:
        return {
            "error": "no se pudo parsear salida",
            "stdout": proceso.stdout,
            "stderr": proceso.stderr
        }
 
    # guardar en DB
    query = text("""
    INSERT INTO models (
        nombre,
        version,
        archivo,
        accuracy,
        f1_score,
        fecha_entrenamiento,
        activo,
        tipo   
    )
    VALUES (
        :nombre,
        :version,
        :archivo,
        :accuracy,
        :f1,
        :fecha,
        :activo,
        :tipo
    )
    ON CONFLICT (archivo)
    DO UPDATE SET
        accuracy = EXCLUDED.accuracy,
        f1_score = EXCLUDED.f1_score,
        fecha_entrenamiento = EXCLUDED.fecha_entrenamiento,
        activo = EXCLUDED.activo
    """)
 
    with engine.connect() as conn:
        if data["promovido"]:
            # Libera el slot de "activo" para este tipo antes de insertar, o el INSERT de abajo viola unico_modelo_activo_por_tipo si ya habia otro modelo de tipo activo.
            deactivate_query = text("""
                UPDATE models
                SET activo = false
                WHERE tipo = :tipo AND activo = true AND archivo != :archivo
            """)
            conn.execute(deactivate_query, {
                "tipo": "padtypes",
                "archivo": data["modelo_nuevo"]
            })
 
        conn.execute(query, {
            "nombre": "clasificador_tickets",
            "version": data["version_nuevo"],
            "archivo": data["modelo_nuevo"],
            "accuracy": data["accuracy_new"],
            "f1": data["f1_new"],
            "fecha": datetime.now(),
            "activo": data["promovido"],
            "tipo": "padtypes"
        })
        conn.commit()
    
    recarga = _recargar_si_promovido("padtypes", data["promovido"])
    return {
        "status": "evaluation executed",
        "metrics": data, "recarga": recarga
    }

# endpoint para ejecutar evaluación del modelo de categoria
 
@app.post("/evaluate-category")
def evaluate_category_model(username: str = Depends(autenticar_usuario)):
 
    query = text("""
        SELECT accuracy, f1_score
        FROM models
        WHERE activo = true AND tipo = 'categoria'
        ORDER BY fecha_entrenamiento DESC
        LIMIT 1
    """)
 
    modelo_activo = None
 
    try:
        with engine.connect() as conn:
            result = conn.execute(query)
            modelo_activo = result.mappings().first()
    except Exception as e:
        logger.error(f"Error consultando el modelo activo (categoria): {e}")
 
    accuracy_actual = modelo_activo["accuracy"] if modelo_activo else None
    f1_actual = modelo_activo["f1_score"] if modelo_activo else None
 
    proceso = subprocess.run(
        [
            "python",
            "evaluate_model_categoria.py",
            str(accuracy_actual),
            str(f1_actual)
        ],
        cwd=CATEGORY_SCRIPTS_DIR,
        capture_output=True,
        text=True
    )
 
    try:
        output_lines = proceso.stdout.strip().split("\n")
        json_line = output_lines[-1]
        data = json.loads(json_line)
    except Exception as e:
        return {
            "error": "no se pudo parsear salida",
            "stdout": proceso.stdout,
            "stderr": proceso.stderr
        }
 
    # guardar en DB
    query = text("""
    INSERT INTO models (
        nombre,
        version,
        archivo,
        accuracy,
        f1_score,
        fecha_entrenamiento,
        activo,
        tipo
    )
    VALUES (
        :nombre,
        :version,
        :archivo,
        :accuracy,
        :f1,
        :fecha,
        :activo,
        :tipo
    )
    ON CONFLICT (archivo)
    DO UPDATE SET
        accuracy = EXCLUDED.accuracy,
        f1_score = EXCLUDED.f1_score,
        fecha_entrenamiento = EXCLUDED.fecha_entrenamiento,
        activo = EXCLUDED.activo
    """)
 
    with engine.connect() as conn:
        if data["promovido"]:
            deactivate_query = text("""
                UPDATE models
                SET activo = false
                WHERE tipo = :tipo AND activo = true AND archivo != :archivo
            """)
            conn.execute(deactivate_query, {
                "tipo": "categoria",
                "archivo": data["modelo_nuevo"]
            })
 
        conn.execute(query, {
            "nombre": "clasificador_categoria",
            "version": data["version_nuevo"],
            "archivo": data["modelo_nuevo"],
            "accuracy": data["accuracy_new"],
            "f1": data["f1_new"],
            "fecha": datetime.now(),
            "activo": data["promovido"],
            "tipo": "categoria"
        })
        conn.commit()
    
    recarga = _recargar_si_promovido("categoria", data["promovido"])
    return {
        "status": "evaluation executed",
        "metrics": data, "recarga": recarga
    }
 
# endpoint para ejecutar evaluación del modelo de subcategoria
 
@app.post("/evaluate-subcategory")
def evaluate_subcategory_model(username: str = Depends(autenticar_usuario)):
 
    query = text("""
        SELECT accuracy, f1_score
        FROM models
        WHERE activo = true AND tipo = 'subcategoria'
        ORDER BY fecha_entrenamiento DESC
        LIMIT 1
    """)
 
    modelo_activo = None
 
    try:
        with engine.connect() as conn:
            result = conn.execute(query)
            modelo_activo = result.mappings().first()
    except Exception as e:
        logger.error(f"Error consultando el modelo activo (subcategoria): {e}")
 
    accuracy_actual = modelo_activo["accuracy"] if modelo_activo else None
    f1_actual = modelo_activo["f1_score"] if modelo_activo else None
 
    proceso = subprocess.run(
        [
            "python",
            "evaluate_model_subcategoria.py",
            str(accuracy_actual),
            str(f1_actual)
        ],
        cwd=CATEGORY_SCRIPTS_DIR,
        capture_output=True,
        text=True
    )
 
    try:
        output_lines = proceso.stdout.strip().split("\n")
        json_line = output_lines[-1]
        data = json.loads(json_line)
    except Exception as e:
        return {
            "error": "no se pudo parsear salida",
            "stdout": proceso.stdout,
            "stderr": proceso.stderr
        }
 
    # guardar en DB
    query = text("""
    INSERT INTO models (
        nombre,
        version,
        archivo,
        accuracy,
        f1_score,
        fecha_entrenamiento,
        activo,
        tipo
    )
    VALUES (
        :nombre,
        :version,
        :archivo,
        :accuracy,
        :f1,
        :fecha,
        :activo,
        :tipo
    )
    ON CONFLICT (archivo)
    DO UPDATE SET
        accuracy = EXCLUDED.accuracy,
        f1_score = EXCLUDED.f1_score,
        fecha_entrenamiento = EXCLUDED.fecha_entrenamiento,
        activo = EXCLUDED.activo
    """)
 
    with engine.connect() as conn:
        if data["promovido"]:
            deactivate_query = text("""
                UPDATE models
                SET activo = false
                WHERE tipo = :tipo AND activo = true AND archivo != :archivo
            """)
            conn.execute(deactivate_query, {
                "tipo": "subcategoria",
                "archivo": data["modelo_nuevo"]
            })
 
        conn.execute(query, {
            "nombre": "clasificador_subcategoria",
            "version": data["version_nuevo"],
            "archivo": data["modelo_nuevo"],
            "accuracy": data["accuracy_new"],
            "f1": data["f1_new"],
            "fecha": datetime.now(),
            "activo": data["promovido"],
            "tipo": "subcategoria"
        })
        conn.commit()
    
    recarga = _recargar_si_promovido("subcategoria", data["promovido"])
    return {
        "status": "evaluation executed",
        "metrics": data, "recarga": recarga
    }

# endpoint para ejecutar evaluación del modelo de grupo

@app.post("/evaluate-group")
def evaluate_group_model(username: str = Depends(autenticar_usuario)):

    query = text("""
        SELECT accuracy, f1_score
        FROM models
        WHERE activo = true AND tipo = 'grupo'
        ORDER BY fecha_entrenamiento DESC
        LIMIT 1
    """)

    modelo_activo = None

    try:
        with engine.connect() as conn:
            modelo_activo = conn.execute(query).mappings().first()
    except Exception as e:
        logger.error(f"Error consultando el modelo activo (grupo): {e}")

    accuracy_actual = modelo_activo["accuracy"] if modelo_activo else None
    f1_actual = modelo_activo["f1_score"] if modelo_activo else None

    proceso = subprocess.run(
        ["python", "evaluate_model_grupo.py", str(accuracy_actual), str(f1_actual)],
        cwd=GROUP_SCRIPTS_DIR,
        capture_output=True,
        text=True
    )

    try:
        data = json.loads(proceso.stdout.strip().split("\n")[-1])
    except Exception:
        return {
            "error": "no se pudo parsear salida",
            "stdout": proceso.stdout,
            "stderr": proceso.stderr
        }

    insert_query = text("""
    INSERT INTO models (nombre, version, archivo, accuracy, f1_score, fecha_entrenamiento, activo, tipo)
    VALUES (:nombre, :version, :archivo, :accuracy, :f1, :fecha, :activo, :tipo)
    ON CONFLICT (archivo)
    DO UPDATE SET
        accuracy = EXCLUDED.accuracy,
        f1_score = EXCLUDED.f1_score,
        fecha_entrenamiento = EXCLUDED.fecha_entrenamiento,
        activo = EXCLUDED.activo
    """)

    with engine.connect() as conn:
        if data["promovido"]:
            conn.execute(text("""
                UPDATE models
                SET activo = false
                WHERE tipo = :tipo AND activo = true AND archivo != :archivo
            """), {"tipo": "grupo", "archivo": data["modelo_nuevo"]})

        conn.execute(insert_query, {
            "nombre": "clasificador_grupo",
            "version": data["version_nuevo"],
            "archivo": data["modelo_nuevo"],
            "accuracy": data["accuracy_new"],
            "f1": data["f1_new"],
            "fecha": datetime.now(),
            "activo": data["promovido"],
            "tipo": "grupo"
        })
        conn.commit()

    recarga = _recargar_si_promovido("grupo", data["promovido"])
    return {
        "status": "evaluation executed",
        "metrics": data, "recarga": recarga
    }

TipoModelo = Literal["padtypes", "categoria", "subcategoria", "grupo"]
 
def _cargar_modelo_por_tipo(tipo: TipoModelo):
    if tipo == "padtypes":
        cargar_modelo_tipo()
    elif tipo == "categoria":
        cargar_modelo_categoria()
    elif tipo == "subcategoria":
        cargar_modelo_subcategoria()
    elif tipo == "grupo":
        cargar_modelo_grupo()
 
def _info_modelo_por_tipo(tipo: TipoModelo):
    if tipo == "padtypes":
        return {
            "tipo": tipo,
            "version": version_modelo,
            "clases": list(modelo.classes_) if modelo is not None else []
        }
    elif tipo == "categoria":
        return {
            "tipo": tipo,
            "version": version_categoria,
            "clases": list(modelo_categoria["label_encoder"].classes_) if modelo_categoria else []
        }
    elif tipo == "subcategoria":
        return {
            "tipo": tipo,
            "version": version_subcategoria,
            "clases": list(modelo_subcategoria["label_encoder"].classes_) if modelo_subcategoria else []
        }
    elif tipo == "grupo":
        return {
            "tipo": tipo,
            "version": version_grupo,
            "clases": list(modelo_grupo["label_encoder"].classes_) if modelo_grupo else []
        }
 
 
# endpoint para recargar modelo (padtypes | categoria | subcategoria)
 
@app.post("/reload-model")
def reload_model(tipo: TipoModelo, username: str = Depends(autenticar_usuario)):
 
    try:
        _cargar_modelo_por_tipo(tipo)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"No se pudo recargar el modelo de '{tipo}': {e}"
        )
 
    info = _info_modelo_por_tipo(tipo)
 
    return {
        "status": "modelo recargado",
        "tipo": tipo,
        "version": info["version"]
    }
 
# endpoint para recargar modelo en caso de ser promovido

def _recargar_si_promovido(tipo: TipoModelo, promovido: bool) -> dict:
    if not promovido:
        return {"recargado": False, "motivo": "modelo no promovido"}
    try:
        _cargar_modelo_por_tipo(tipo)
        return {"recargado": True, "version_activa": _info_modelo_por_tipo(tipo)["version"]}
    except Exception as e:
        logger.error(f"Modelo '{tipo}' promovido pero falló la recarga: {e}")
        return {"recargado": False, "error": str(e)}
 
# endpoint informacion del modelo (padtypes | categoria | subcategoria)
 
@app.get("/model-info")
def model_info(tipo: TipoModelo):
    return _info_modelo_por_tipo(tipo)
 
 
# endpoint para activar un modelo especifico (padtypes | categoria | subcategoria)
 
@app.post("/set-model")
def set_model(nombre_modelo: str, tipo: TipoModelo, username: str = Depends(autenticar_usuario)):
 
    query_buscar = text("""
        SELECT archivo
        FROM models
        WHERE archivo = :archivo AND tipo = :tipo
    """)
 
    query_reset = text("""
        UPDATE models
        SET activo = false
        WHERE activo = true AND tipo = :tipo
    """)
 
    query_activate = text("""
        UPDATE models
        SET activo = true
        WHERE archivo = :archivo AND tipo = :tipo
        RETURNING version
    """)
 
    try:
        with engine.begin() as conn:
 
            # verificar que existe PARA ESE TIPO
            result = conn.execute(query_buscar, {"archivo": nombre_modelo, "tipo": tipo})
            existe = result.mappings().first()
 
            if not existe:
                return {"error": f"modelo '{nombre_modelo}' no existe en DB para tipo='{tipo}'"}
 
            # desactivar solo los del mismo tipo
            conn.execute(query_reset, {"tipo": tipo})
 
            # activar el nuevo
            result = conn.execute(query_activate, {"archivo": nombre_modelo, "tipo": tipo})
            row = result.fetchone()
 
        # recargar el modelo correspondiente en memoria
        _cargar_modelo_por_tipo(tipo)
 
        return {
            "status": "modelo actualizado",
            "tipo": tipo,
            "archivo": nombre_modelo,
            "version": row[0]
        }
 
    except Exception as e:
        return {
            "error": "fallo al cambiar modelo",
            "detalle": str(e)
        }

# endpoint para tickets pendientes de revisión en la tabla maestra

@app.get("/feedback/pending")
def obtener_tickets_pendientes(limit: int = 10, username: str = Depends(autenticar_usuario)):
    query = text("""
        SELECT
            id, code, incident_title, description, cliente_nombre,
            tipo_predicho, tipo_id_predicho, tipo_confianza, tipo_revision,
            categoria_predicha, categoria_id_predicha, categoria_confianza, categoria_revision,
            subcategoria_predicha, subcategoria_id_predicha, subcategoria_confianza, subcategoria_revision,
            grupo_predicho, grupo_id_predicho, grupo_confianza, grupo_revision,
            fecha_creacion
        FROM predicciones
        WHERE notificado = FALSE
          AND (
              tipo_revision         = 'pendiente' OR
              categoria_revision    = 'pendiente' OR
              subcategoria_revision = 'pendiente' OR
              grupo_revision        = 'pendiente'
          )
        ORDER BY fecha_creacion ASC
        LIMIT :limit
    """)
    try:
        with engine.connect() as conn:
            rows = conn.execute(query, {"limit": limit}).mappings().all()
        return {"total": len(rows), "tickets": [dict(r) for r in rows]}
    except Exception as e:
        return {"error": "fallo en consulta", "detalle": str(e)}

# enpoint para consultar estado de un solo ticket
@app.get("/feedback/resumen/{id}")
def obtener_resumen_ticket(id: str, username: str = Depends(autenticar_usuario)):
    query = text("SELECT * FROM predicciones WHERE id = :id")
    try:
        with engine.connect() as conn:
            row = conn.execute(query, {"id": id}).mappings().fetchone()
        if not row:
            return {"error": "ticket no encontrado"}
        return dict(row)
    except Exception as e:
        return {"error": "fallo interno", "detalle": str(e)}

# endpoint para marcar correos enviados en la tabla maestra

@app.post("/feedback/correo-enviado")
def marcar_correo_enviado(ids: List[str] = Body(...), username: str = Depends(autenticar_usuario)):
    query = text("""
        UPDATE predicciones
        SET notificado = TRUE, fecha_actualizacion = NOW()
        WHERE id = ANY(:ids)
        AND notificado = FALSE
        RETURNING id
    """)
    try:
        with engine.connect() as conn:
            result = conn.execute(query, {"ids": ids})
            updated_ids = [row[0] for row in result]
            conn.commit()
        return {
            "ids_recibidos": len(ids),
            "actualizados":  len(updated_ids),
            "status": "ok"
        }
    except Exception as e:
        return {"error": "fallo interno", "detalle": str(e)}

# enpoints de notificacion de errores

# pendientes de notificar
 
@app.get("/tickets-fallidos/hay-pendientes")
def hay_tickets_fallidos_pendientes(username: str = Depends(autenticar_usuario)):
    query = text("""
        SELECT COUNT(*) AS total
        FROM tickets_guardado_fallido
        WHERE notificado = FALSE
    """)
    try:
        with engine.connect() as conn:
            total = conn.execute(query).scalar()
        return {"hay_pendientes": total > 0, "total": total}
    except Exception as e:
        return {"error": "fallo en consulta", "detalle": str(e)}

# endpoint para recuperar el detalle de los tickets con errores
 
@app.get("/tickets-fallidos/pendientes")
def obtener_tickets_fallidos_pendientes(limit: int = 50, username: str = Depends(autenticar_usuario)):
    query = text("""
        SELECT
            id, incidente_codigo, tipo, categoria, subcategoria, grupo,
            paso, mensaje_error, fecha_deteccion
        FROM tickets_guardado_fallido
        WHERE notificado = FALSE
        ORDER BY fecha_deteccion ASC
        LIMIT :limit
    """)
    try:
        with engine.connect() as conn:
            rows = conn.execute(query, {"limit": limit}).mappings().all()
        return {"total": len(rows), "tickets": [dict(r) for r in rows]}
    except Exception as e:
        return {"error": "fallo en consulta", "detalle": str(e)}

# endpoint para marcar como notificados los errores ya enviados por correo
 
@app.post("/tickets-fallidos/notificado")
def marcar_tickets_fallidos_notificados(ids: List[int] = Body(..., embed=True), username: str = Depends(autenticar_usuario)):
    query = text("""
        UPDATE tickets_guardado_fallido
        SET notificado = TRUE, fecha_notificado = NOW()
        WHERE id = ANY(:ids)
          AND notificado = FALSE
        RETURNING id
    """)
    try:
        with engine.connect() as conn:
            result = conn.execute(query, {"ids": ids})
            updated_ids = [row[0] for row in result]
            conn.commit()
        return {
            "ids_recibidos": len(ids),
            "actualizados": len(updated_ids),
            "status": "ok"
        }
    except Exception as e:
        return {"error": "fallo interno", "detalle": str(e)}

# endpoint para confirmar ticket

@app.post("/feedback/confirm")
def confirmar_ticket_completo(
    payload: ConfirmacionTicketCompleto,
    username: str = Depends(autenticar_usuario)
):
    try:
        with engine.begin() as conn:
            pred = conn.execute(
                text("SELECT * FROM predicciones WHERE id = :id"),
                {"id": payload.id}
            ).mappings().fetchone()

            if not pred:
                return {"error": "ticket no encontrado en predicciones"}

            campos_actualizados = []

            if pred["tipo_revision"] == "pendiente":
                _guardar_correccion(
                    conn, payload.id, "tipo",
                    pred["tipo_predicho"], pred["tipo_id_predicho"],
                    pred["tipo_predicho"], pred["tipo_id_predicho"],
                    "confirmado", username
                )
                campos_actualizados.append("tipo")

            if pred["categoria_revision"] == "pendiente":
                _guardar_correccion(
                    conn, payload.id, "categoria",
                    pred["categoria_predicha"], pred["categoria_id_predicha"],
                    pred["categoria_predicha"], pred["categoria_id_predicha"],
                    "confirmado", username
                )
                campos_actualizados.append("categoria")

            if pred["subcategoria_revision"] == "pendiente":
                _guardar_correccion(
                    conn, payload.id, "subcategoria",
                    pred["subcategoria_predicha"], pred["subcategoria_id_predicha"],
                    pred["subcategoria_predicha"], pred["subcategoria_id_predicha"],
                    "confirmado", username
                )
                campos_actualizados.append("subcategoria")

            if pred["grupo_revision"] == "pendiente":
                _guardar_correccion(
                    conn, payload.id, "grupo",
                    pred["grupo_predicho"], pred["grupo_id_predicho"],
                    pred["grupo_predicho"], pred["grupo_id_predicho"],
                    "confirmado", username
                )
                campos_actualizados.append("grupo")

            if not campos_actualizados:
                return {"status": "sin cambios", "detalle": "ninguna dimensión estaba pendiente"}

        return {"status": "confirmado", "ticket_id": payload.id, "campos_actualizados": campos_actualizados}
    except Exception as e:
        return {"error": "fallo interno", "detalle": str(e)}
    
@app.post("/feedback/corregir")
def corregir_ticket_completo(
    payload: CorreccionTicketCompleto,
    username: str = Depends(autenticar_usuario)
):
    try:
        with engine.begin() as conn:
            pred = conn.execute(
                text("SELECT * FROM predicciones WHERE id = :id"),
                {"id": payload.id}
            ).mappings().fetchone()

            if not pred:
                return {"error": "ticket no encontrado en predicciones"}

            campos_actualizados = []

            if payload.tipo_nombre:
                if payload.tipo_nombre not in mapa_ids:
                    return {"error": "tipo invalido", "tipos_validos": list(mapa_ids.keys())}
                tipo_id_corregido = mapa_ids[payload.tipo_nombre]
                _guardar_correccion(
                    conn, payload.id, "tipo",
                    pred["tipo_predicho"], pred["tipo_id_predicho"],
                    payload.tipo_nombre, tipo_id_corregido,
                    "corregido", username
                )
                campos_actualizados.append("tipo")

            _guardar_correccion(
                conn, payload.id, "categoria",
                pred["categoria_predicha"], pred["categoria_id_predicha"],
                payload.categoria_nombre, payload.categoria_id,
                "corregido", username
            )
            campos_actualizados.append("categoria")

            if payload.subcategoria_id:
                _guardar_correccion(
                    conn, payload.id, "subcategoria",
                    pred["subcategoria_predicha"], pred["subcategoria_id_predicha"],
                    payload.subcategoria_nombre, payload.subcategoria_id,
                    "corregido", username
                )
                campos_actualizados.append("subcategoria")

            if payload.grupo_nombre:
                if modelo_grupo is not None and payload.grupo_nombre not in modelo_grupo["catalogo_grupos_activos"]:
                    return {"error": "grupo invalido", "grupos_validos": modelo_grupo["catalogo_grupos_activos"]}
                grupo_id_corregido = payload.grupo_id or _grupo_id(payload.grupo_nombre)
                _guardar_correccion(
                    conn, payload.id, "grupo",
                    pred["grupo_predicho"], pred["grupo_id_predicho"],
                    payload.grupo_nombre, grupo_id_corregido,
                    "corregido", username
                )
                campos_actualizados.append("grupo")

        return {"status": "corregido", "ticket_id": payload.id, "campos_actualizados": campos_actualizados}
    except Exception as e:
        return {"error": "fallo interno", "detalle": str(e)}

# endpoint para recuperar estado de tickets de feedback por medio de id

@app.get("/feedback/revision/{ticket_id}")
def obtener_revision_ticket(ticket_id: str, username: str = Depends(autenticar_usuario)):
 
    query = text("""
        SELECT id, incident_title, tipo_predicho, tipo_confianza, fecha_creacion, tipo_revision
        FROM predicciones
        WHERE id = :ticket_id
    """)

    try:
        with engine.connect() as conn:
            result = conn.execute(query, {"ticket_id": ticket_id})
            row = result.mappings().first()

        if not row:
            raise HTTPException(status_code=404, detail=f"Ticket '{ticket_id}' no encontrado")

        return {
            "id": row["id"],
            "incident_title": row["incident_title"],
            "tipo_predicho": row["tipo_predicho"],
            "confianza": row["tipo_confianza"],
            "fecha": str(row["fecha_creacion"]) if row["fecha_creacion"] else None,
            "ml_revision": row["tipo_revision"],
        }
 
    except HTTPException:
        raise
    except Exception as e:
        return {"error": "fallo en consulta", "detalle": str(e)}
    

# endpoint para obtener métricas de feedback

@app.get("/metrics")
def obtener_metricas(username: str = Depends(autenticar_usuario)):

    query = text("""
        SELECT
            COUNT(*) as total_predicciones,
            SUM(CASE WHEN tipo_revision = 'NA' THEN 1 ELSE 0 END) as auto_aceptados,
            SUM(CASE WHEN tipo_revision = 'pendiente' THEN 1 ELSE 0 END) as pendientes,
            SUM(CASE WHEN tipo_revision = 'confirmado' THEN 1 ELSE 0 END) as confirmados,
            SUM(CASE WHEN tipo_revision = 'corregido' THEN 1 ELSE 0 END) as corregidos,
            AVG(tipo_confianza) as confianza_promedio
        FROM predicciones
        WHERE tipo_predicho IS NOT NULL
    """)

    with engine.connect() as conn:
        result = conn.execute(query).mappings().first()
    
    return result

# endpoint para obtener precision real de todos los tickets revisados, ¿cuántos estaban bien clasificados?

@app.get("/metrics/accuracy")
def accuray(username: str = Depends(autenticar_usuario)):

    query = text("""
        SELECT
            COUNT(*) FILTER (WHERE p.tipo_id_predicho = c.valor_id_corregido) * 1.0 /
            NULLIF(COUNT(*), 0)
            AS accuracy
        FROM predicciones p
        JOIN correcciones c ON c.prediccion_id = p.id AND c.campo = 'tipo'
        WHERE c.accion IN ('confirmado', 'corregido')
    """)

    with engine.connect() as conn:
        result = "exactitud de prediccion segun los datos de retroalimentacion: " + str(conn.execute(query).scalar())

    return result

# ####################################################
# -------------Prediccion de Categoria---------------
# ####################################################

@app.post("/categoria/predict")
def predecir_categoria(ticket: TicketCategoria, username: str = Depends(autenticar_usuario)):

    if modelo_categoria is None:
        return {
            "code": ticket.code, "id": ticket.id,
            "cliente": "/", "categoria": "/",
            "confianza": 0.0, "top": [],
            "modelo_version": version_categoria
        }

    cliente_nombre = modelo_categoria["mapa_clientes"].get(ticket.client_id.upper(), "/")

    if cliente_nombre == "/":
        logger.warning(f"client_id no reconocido: {ticket.client_id}")
        return {
            "code": ticket.code, "id": ticket.id,
            "cliente": "/", "categoria": "/",
            "confianza": 0.0, "top": [],
            "modelo_version": version_categoria
        }

    cats_cliente = modelo_categoria["mapa_cliente_categorias"].get(cliente_nombre, [])

    if not cats_cliente:
        logger.warning(f"Sin categorías para cliente: {cliente_nombre}")
        return {
            "code": ticket.code, "id": ticket.id,
            "cliente": cliente_nombre, "categoria": "/",
            "confianza": 0.0, "top": [],
            "modelo_version": version_categoria
        }

    le              = modelo_categoria["label_encoder"]
    indices_validos = [i for i, cls in enumerate(le.classes_) if cls in cats_cliente]

    titulo_limpio = limpiar_texto(ticket.titulo or "")
    desc_limpia   = limpiar_texto(ticket.descripcion or "")
    texto = f"[{cliente_nombre}] {titulo_limpio} {titulo_limpio} {titulo_limpio} {desc_limpia}".strip()[:1200]

    if not texto.strip():
        return {
            "code": ticket.code, "id": ticket.id,
            "cliente": cliente_nombre, "categoria": "/",
            "confianza": 0.0, "top": [],
            "modelo_version": version_categoria
        }

    top              = _predecir_con_filtro(embedder_categoria, modelo_categoria, texto, indices_validos)
    categoria_nombre = top[0]["nombre"]
    confianza        = top[0]["probabilidad"]
    categoria_id     = MAPA_NOMBRE_A_ID.get(categoria_nombre, "/")

    registrar_prediccion(
        ticket_id=ticket.id, code=ticket.code, titulo=ticket.titulo, descripcion=ticket.descripcion,
        client_id=ticket.client_id, cliente_nombre=cliente_nombre,
        categoria={"valor": categoria_nombre, "id": categoria_id, "confianza": confianza, "modelo_version": version_categoria}
    )

    return {
        "code":           ticket.code,
        "id":             ticket.id,
        "cliente":        cliente_nombre,
        "categoria":      categoria_nombre,
        "categoria_id":   categoria_id,
        "confianza":      confianza,
        "modelo_version": version_categoria
    }

@app.post("/categoria/reload")
def reload_categoria(username: str = Depends(autenticar_usuario)):
    cargar_modelo_categoria()
    return {"status": "modelo de categoría recargado", "version": version_categoria}

@app.get("/categoria/model-info")
def categoria_model_info():
    if modelo_categoria is None:
        raise HTTPException(status_code=503, detail="Modelo de categoría no cargado")
    return {
        "version":  version_categoria,
        "clases":   list(modelo_categoria["label_encoder"].classes_),
        "metricas": modelo_categoria.get("metricas", {})
    }

# -------------- enpoints para recuperar categorias validas--------------

@app.get("/categoria/opciones")
def opciones_categoria(
    client_id: str, 
    username: str = Depends(autenticar_usuario)):
    cliente_nombre = modelo_categoria["mapa_clientes"].get(client_id.upper(), "/")
    if cliente_nombre == "/":
        return {"cliente": None, "opciones": []}

    cats_cliente = modelo_categoria["mapa_cliente_categorias"].get(cliente_nombre, [])
    opciones = [
        {"nombre": nombre, "id": MAPA_NOMBRE_A_ID.get(nombre, "/")}
        for nombre in cats_cliente
    ]
    return {"cliente": cliente_nombre, "opciones": opciones}

@app.get("/subcategoria/opciones")
def opciones_subcategoria(
    client_id: str,
    categoria: str,
    username: str = Depends(autenticar_usuario)
):
    cliente_nombre = modelo_categoria["mapa_clientes"].get(
        client_id.upper(),
        "/"
    )

    if cliente_nombre == "/":
        return {
            "cliente": None,
            "categoria": categoria,
            "opciones": []
        }

    clave = (cliente_nombre, categoria)

    subcats = modelo_subcategoria[
        "mapa_padre_subcategorias"
    ].get(clave, [])

    if not subcats:
        return {
            "cliente": cliente_nombre,
            "categoria": categoria,
            "opciones": [
                {
                    "nombre": "/",
                    "id": "/"
                }
            ]
        }

    opciones = [
        {
            "nombre": nombre,
            "id": MAPA_NOMBRE_A_ID.get(nombre, "/")
        }
        for nombre in subcats
    ]

    return {
        "cliente": cliente_nombre,
        "categoria": categoria,
        "opciones": opciones
    }

# ##########################################################
# -----------------Predict Subcategoria---------------------
# ##########################################################

@app.post("/subcategoria/predict")
def predecir_subcategoria(ticket: TicketSubcategoria, username: str = Depends(autenticar_usuario)):

    if modelo_subcategoria is None:
        return {
            "code": ticket.code, "id": ticket.id,
            "cliente": "/", "categoria_padre": ticket.categoria_padre,
            "subcategoria": "/", "confianza": 0.0, "top": [],
            "modelo_version": version_subcategoria
        }

    # Resolver cliente
    mapa_clientes  = modelo_subcategoria["mapa_clientes"]
    cliente_nombre = modelo_subcategoria["mapa_clientes"].get(ticket.client_id.upper(), "/")

    if cliente_nombre == "/":
        logger.warning(f"client_id no reconocido: {ticket.client_id}")
        return {
            "code": ticket.code, "id": ticket.id,
            "cliente": "/", "categoria_padre": ticket.categoria_padre,
            "subcategoria": "/", "confianza": 0.0, "top": [],
            "modelo_version": version_subcategoria
        }

    # Subcategorías válidas para (cliente, padre)
    clave   = (cliente_nombre, ticket.categoria_padre)
    subcats = modelo_subcategoria["mapa_padre_subcategorias"].get(clave, [])

    if not subcats:
        subcats = modelo_subcategoria["mapa_solo_padre_subcats"].get(ticket.categoria_padre, [])
        logger.warning(f"Fallback a mapa_solo_padre: cliente={cliente_nombre}, padre={ticket.categoria_padre}")

    if not subcats:
        logger.warning(f"Sin subcategorías para cliente={cliente_nombre}, padre={ticket.categoria_padre}")
        return {
            "code": ticket.code, "id": ticket.id,
            "cliente": cliente_nombre, "categoria_padre": ticket.categoria_padre,
            "subcategoria": "/", "confianza": 0.0, "top": [],
            "modelo_version": version_subcategoria
        }

    le              = modelo_subcategoria["label_encoder"]
    indices_validos = [i for i, cls in enumerate(le.classes_) if cls in subcats]

    titulo_limpio = limpiar_texto(ticket.titulo or "")
    desc_limpia   = limpiar_texto(ticket.descripcion or "")
    texto = (
        f"[{cliente_nombre}][{ticket.categoria_padre}] "
        f"{titulo_limpio} {titulo_limpio} {titulo_limpio} {desc_limpia}"
    ).strip()[:1200]

    if not texto.strip():
        return {
            "code": ticket.code, "id": ticket.id,
            "cliente": cliente_nombre, "categoria_padre": ticket.categoria_padre,
            "subcategoria": "/", "confianza": 0.0, "top": [],
            "modelo_version": version_subcategoria
        }

    top             = _predecir_con_filtro(embedder_subcategoria, modelo_subcategoria, texto, indices_validos)
    subcat_nombre   = top[0]["nombre"]
    confianza       = top[0]["probabilidad"]
    subcategoria_id = MAPA_NOMBRE_A_ID.get(subcat_nombre, "/")

    # si duda en subcategoría, registrar también la categoría padre
    categoria_padre_id = MAPA_NOMBRE_A_ID.get(ticket.categoria_padre, "/")

    registrar_prediccion(
        ticket_id=ticket.id, code=ticket.code, titulo=ticket.titulo, descripcion=ticket.descripcion,
        client_id=ticket.client_id, cliente_nombre=cliente_nombre,
        subcategoria={"valor": subcat_nombre, "id": subcategoria_id, "confianza": confianza, "modelo_version": version_subcategoria}
    )

    return {
        "code":             ticket.code,
        "id":               ticket.id,
        "cliente":          cliente_nombre,
        "categoria_padre":  ticket.categoria_padre,
        "subcategoria":     subcat_nombre,
        "subcategoria_id":  subcategoria_id,
        "confianza":        confianza,
        "modelo_version":   version_subcategoria,
        "top": top
    }

@app.post("/subcategoria/reload")
def reload_subcategoria(username: str = Depends(autenticar_usuario)):
    cargar_modelo_subcategoria()
    return {"status": "modelo de subcategoría recargado", "version": version_subcategoria}


@app.get("/subcategoria/model-info")
def subcategoria_model_info():
    if modelo_subcategoria is None:
        raise HTTPException(status_code=503, detail="Modelo de subcategoría no cargado")
    return {
        "version":  version_subcategoria,
        "clases":   list(modelo_subcategoria["label_encoder"].classes_),
        "metricas": modelo_subcategoria.get("metricas", {})
    }

# ##########################################################
# -----------------Prediccion de Grupo----------------------
# ##########################################################

@app.post("/grupo/predict")
def predecir_grupo_endpoint(ticket: TicketGrupo, username: str = Depends(autenticar_usuario)):

    if modelo_grupo is None:
        raise HTTPException(status_code=503, detail="Modelo de grupo no cargado")

    cliente_nombre = modelo_categoria["mapa_clientes"].get(ticket.client_id.upper(), "/")

    grupo = predecir_grupo(cliente_nombre, ticket.tipo, ticket.categoria, ticket.subcategoria or "", ticket.titulo)

    registrar_prediccion(
        ticket_id=ticket.id, code=ticket.code, titulo=ticket.titulo, descripcion=ticket.descripcion,
        client_id=ticket.client_id, cliente_nombre=cliente_nombre,
        grupo={"valor": grupo["valor"], "id": grupo["id"], "confianza": grupo["confianza"], "modelo_version": version_grupo}
    )

    return {
        "code":           ticket.code,
        "id":             ticket.id,
        "cliente":        cliente_nombre,
        "grupo":          grupo["valor"],
        "grupo_id":       grupo["id"],
        "confianza":      grupo["confianza"],
        "modelo_version": version_grupo,
        "top":            grupo["top"],
    }


@app.get("/grupo/opciones")
def opciones_grupo(
    client_id: str, 
    username: str = Depends(autenticar_usuario)):
    """Grupos válidos para el desplegable de corrección (los del cliente; si no hay, todos)."""
    if modelo_grupo is None:
        raise HTTPException(status_code=503, detail="Modelo de grupo no cargado")
    cliente_nombre = modelo_categoria["mapa_clientes"].get(client_id.upper(), "/")
    nombres = list(modelo_grupo["mapa_cliente_grupos"].get(cliente_nombre, {}).keys())
    if not nombres:
        nombres = list(modelo_grupo["catalogo_grupos_activos"])

    return {
        "cliente": cliente_nombre if cliente_nombre != "/" else None,
        "opciones": [{"nombre": n, "id": _grupo_id(n)} for n in nombres],
    }


@app.post("/grupo/reload")
def reload_grupo(username: str = Depends(autenticar_usuario)):
    cargar_modelo_grupo()
    return {"status": "modelo de grupo recargado", "version": version_grupo}


@app.get("/grupo/model-info")
def grupo_model_info():
    if modelo_grupo is None:
        raise HTTPException(status_code=503, detail="Modelo de grupo no cargado")
    return {
        "version":  version_grupo,
        "clases":   list(modelo_grupo["label_encoder"].classes_),
        "metricas": modelo_grupo.get("metricas", {}),
    }
