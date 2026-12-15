import json
import os
import re
from datetime import datetime

import numpy as np
import pandas as pd
import joblib
import torch

from sentence_transformers import SentenceTransformer
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import accuracy_score, f1_score, classification_report
from sklearn.svm import LinearSVC
from sklearn.calibration import CalibratedClassifierCV

# Copia text_preprocessing.py dentro de esta carpeta (PredictGroup)
from text_preprocessing import limpiar_texto


# =============================================================================
# CONFIGURACIÓN
# =============================================================================

DATASET_PATH     = "../data/dataset-training-grupo.csv"
CATEGORIAS_PATH  = "../data/categorias-activas.csv"
CLIENTES_PATH    = "../data/clientes.csv"
GRUPOS_PATH      = "../data/grupos-activos.csv"
MODEL_OUTPUT_DIR = "../models/"

os.makedirs(MODEL_OUTPUT_DIR, exist_ok=True)

# Separadores
SEP_DATASET    = ";"
SEP_CATEGORIAS = ";"
SEP_CLIENTES   = ";"
SEP_GRUPOS     = ";"

# utf-8-sig tolera el BOM de las exportaciones de Excel; si falla, prueba "latin-1"
ENCODING = "utf-8-sig"

# Columnas del dataset de tickets
COL_CODIGO    = "Código"
COL_TITULO    = "Título"
COL_CLIENTE   = "Cliente"
COL_TIPO      = "Tipo"
COL_CATEGORIA = "Categoría"
COL_SUBCAT    = "Subcategoría"
COL_GRUPO     = "Grupo"

# Columnas de grupos-activos.csv (Inactive = FALSE significa grupo activo)
COL_GRUPO_ID       = "Group_id"
COL_GRUPO_NOMBRE   = "Group_name"
COL_GRUPO_INACTIVO = "Inactive"

# Si es True, solo se entrena con grupos activos (Inactive == FALSE): un grupo dado de
# baja no se puede asignar, así que no tiene sentido predecirlo.
SOLO_GRUPOS_ACTIVOS = True

# Incluir el título en el texto de entrada
USAR_TITULO = True

EMBEDDING_MODEL = "paraphrase-multilingual-MiniLM-L12-v2"

BATCH_SIZE   = 64
TEST_SIZE    = 0.2
RANDOM_STATE = 42

# Mínimo TÉCNICO 
MIN_TICKETS_TECNICO = 5

# Tras una primera pasada, los grupos con F1 < umbral en test se excluyen del
# clasificador final. Poner en 0 para desactivar el filtro por confianza.
UMBRAL_F1_CONFIANZA = 0.50

SIN_SUBCATEGORIA = "SIN_SUBCATEGORIA"


def crear_clasificador():
    svc = LinearSVC(
        C=0.5,
        max_iter=2000,
        class_weight="balanced",
        random_state=RANDOM_STATE
    )
    return CalibratedClassifierCV(svc, cv=3)


def limpiar_nombre(valor):
    if pd.isna(valor):
        return np.nan
    texto = re.sub(r"\s+", " ", str(valor)).strip()
    return texto if texto else np.nan


def clave(valor):
    n = limpiar_nombre(valor)
    return n.casefold() if isinstance(n, str) else np.nan


def canonizar(serie, catalogo_nombres):
    por_clave = {clave(n): limpiar_nombre(n) for n in catalogo_nombres if pd.notna(n)}
    llaves = serie.map(clave)
    canon = llaves.map(por_clave)
    en_catalogo = canon.notna()
    return canon.fillna(serie.map(limpiar_nombre)), en_catalogo


# =============================================================================
# 1. CARGAR DATOS
# =============================================================================

data     = pd.read_csv(DATASET_PATH,    sep=SEP_DATASET,    encoding=ENCODING, dtype=str)
cats     = pd.read_csv(CATEGORIAS_PATH, sep=SEP_CATEGORIAS, encoding=ENCODING, dtype=str)
clientes = pd.read_csv(CLIENTES_PATH,   sep=SEP_CLIENTES,   encoding=ENCODING, dtype=str)
grupos   = pd.read_csv(GRUPOS_PATH,     sep=SEP_GRUPOS,     encoding=ENCODING, dtype=str)

for df_ in (data, cats, clientes, grupos):
    df_.columns = df_.columns.str.strip()

print("\n[1/8] Archivos cargados:")
print(f"    Tickets    : {len(data):,}")
print(f"    Categorías : {len(cats):,}")
print(f"    Clientes   : {len(clientes):,}")
print(f"    Grupos     : {len(grupos):,}")

# Un ticket por código (por si el export trae duplicados)
if COL_CODIGO in data.columns:
    antes = len(data)
    data = data.drop_duplicates(subset=[COL_CODIGO])
    if antes != len(data):
        print(f"    Códigos duplicados eliminados: {antes - len(data):,}")

for c in (COL_CLIENTE, COL_TIPO, COL_CATEGORIA, COL_SUBCAT, COL_GRUPO):
    data[c] = data[c].map(limpiar_nombre)


# =============================================================================
# 2. CATÁLOGOS: grupos, clientes, categorías
# =============================================================================

print(f"\n[2/8] Cruzando nombres con los catálogos...")

# --- Grupos ------------------------------------------------------------------
grupos[COL_GRUPO_NOMBRE] = grupos[COL_GRUPO_NOMBRE].map(limpiar_nombre)
if COL_GRUPO_INACTIVO in grupos.columns:
    inactivo = grupos[COL_GRUPO_INACTIVO].str.strip().str.upper() == "TRUE"
elif "Active" in grupos.columns:          # por si el export trae la columna invertida
    inactivo = grupos["Active"].str.strip().str.upper() != "TRUE"
else:
    raise ValueError(f"grupos-activos.csv no tiene columna '{COL_GRUPO_INACTIVO}' ni 'Active'. "
                     f"Columnas: {list(grupos.columns)}")

print(f"    Grupos activos: {(~inactivo).sum():,} | inactivos: {inactivo.sum():,}")

if SOLO_GRUPOS_ACTIVOS:
    grupos = grupos[~inactivo]

catalogo_grupos_activos = sorted(grupos[COL_GRUPO_NOMBRE].dropna().unique().tolist())

# nombre → UUID del grupo
mapa_grupo_nombre_id = dict(zip(grupos[COL_GRUPO_NOMBRE], grupos[COL_GRUPO_ID].str.strip()))
data[COL_GRUPO], grupo_en_cat = canonizar(data[COL_GRUPO], catalogo_grupos_activos)

# --- Clientes ----------------------------------------------------------------
data[COL_CLIENTE], cliente_en_cat = canonizar(
    data[COL_CLIENTE], clientes["name"].dropna().tolist()
)

# --- Categorías---------------------
cats["padCategories_id"] = cats["padCategories_id"].replace("", np.nan)
cats_padre = cats[cats["padCategories_id"].isna()]
cats_hijo  = cats[cats["padCategories_id"].notna()]

data[COL_CATEGORIA], padre_en_cat = canonizar(data[COL_CATEGORIA], cats_padre["name"].tolist())
data[COL_SUBCAT],    hijo_en_cat  = canonizar(data[COL_SUBCAT],    cats_hijo["name"].tolist())

sin_sub = data[COL_SUBCAT].isna()
hijo_en_cat = hijo_en_cat | sin_sub                      # vacía no cuenta como error
data[COL_SUBCAT] = data[COL_SUBCAT].fillna(SIN_SUBCATEGORIA)

print(f"    Grupo fuera del catálogo      : {(~grupo_en_cat).sum():,} tickets")
print(f"    Cliente fuera del catálogo    : {(~cliente_en_cat).sum():,} tickets")
print(f"    Categoría fuera del catálogo  : {(~padre_en_cat).sum():,} tickets")
print(f"    Subcategoría fuera del catálogo: {(~hijo_en_cat).sum():,} tickets "
      f"(sin subcategoría: {sin_sub.sum():,})")

# Detalle de lo que no cruza
for etiqueta, mascara, col in [
    ("Clientes", ~cliente_en_cat, COL_CLIENTE),
    ("Categorías", ~padre_en_cat, COL_CATEGORIA),
    ("Subcategorías", ~hijo_en_cat, COL_SUBCAT),
    ("Grupos", ~grupo_en_cat, COL_GRUPO),
]:
    top = data.loc[mascara, col].value_counts().head(5)
    if len(top):
        print(f"    {etiqueta} sin cruzar (top 5): {top.to_dict()}")


# =============================================================================
# 3. FILTRAR TICKETS
# =============================================================================

print(f"\n[3/8] Filtrando tickets...")

antes = len(data)
# El grupo es la etiqueta: debe existir en el catálogo. Cliente y categoría solo se exigen completos
data = data[grupo_en_cat.reindex(data.index, fill_value=False)]
data = data.dropna(subset=[COL_GRUPO, COL_CLIENTE, COL_CATEGORIA, COL_TIPO])
if data.empty:
    raise ValueError(
        "No quedaron tickets con grupo, cliente, tipo y categoría válidos. "
        "Revisa los nombres de columnas, separadores y la coincidencia con los catálogos."
    )
print(f"    Tickets utilizables: {len(data):,}  (descartados: {antes - len(data):,})")

# --- Mapas de apoyo para la API: qué grupos se usan realmente ----------------
def contar_grupos_por(df, col_llave):
    """{llave: {grupo: n_tickets}} ordenado de mayor a menor (llaves siempre str)."""
    resultado = {}
    for (llave, grupo), n in df.groupby([col_llave, COL_GRUPO]).size().items():
        resultado.setdefault(str(llave), {})[str(grupo)] = int(n)
    return {
        k: dict(sorted(v.items(), key=lambda kv: kv[1], reverse=True))
        for k, v in resultado.items()
    }


mapa_cliente_grupos = contar_grupos_por(data, COL_CLIENTE)
mapa_padre_grupos   = contar_grupos_por(data, COL_CATEGORIA)

with open(f"{MODEL_OUTPUT_DIR}mapa_grupos.json", "w", encoding="utf-8") as f:
    json.dump(
        {"por_cliente": mapa_cliente_grupos, "por_categoria_padre": mapa_padre_grupos},
        f, ensure_ascii=False, indent=2
    )
print(f"    Mapa exportado: {MODEL_OUTPUT_DIR}mapa_grupos.json")


# =============================================================================
# 4. PREPROCESAMIENTO DE TEXTO
# =============================================================================

print(f"\n[4/8] Preprocesando texto...")

data["titulo_limpio"] = data[COL_TITULO].fillna("").apply(limpiar_texto)

# Formato: [CLIENTE][TIPO][CATEGORÍA][SUBCATEGORÍA] título
prefijo = (
    "[" + data[COL_CLIENTE]   + "]" +
    "[" + data[COL_TIPO]      + "]" +
    "[" + data[COL_CATEGORIA] + "]" +
    "[" + data[COL_SUBCAT]    + "]"
)
data["texto"] = (prefijo + " " + data["titulo_limpio"] if USAR_TITULO else prefijo).str[:1200]
print(f"    Usar título: {USAR_TITULO}")

print(f"    Longitud media del texto: {data['texto'].str.len().mean():.0f} caracteres")
print(f"    Ejemplo: {data['texto'].iloc[0][:150]}...")


# =============================================================================
# 5. MÍNIMO TÉCNICO + ENCODING
# =============================================================================

print(f"\n[5/8] Aplicando mínimo técnico y codificando etiquetas...")

conteo = data[COL_GRUPO].value_counts()   # conteo REAL, se conserva para el reporte

print(f"    Distribución por rangos:")
print(f"      >= 1000 tickets : {(conteo >= 1000).sum()} grupos")
print(f"      100 - 999       : {((conteo >= 100) & (conteo < 1000)).sum()} grupos")
print(f"      10 - 99         : {((conteo >= 10)  & (conteo < 100)).sum()} grupos")
print(f"      {MIN_TICKETS_TECNICO} - 9           : {((conteo >= MIN_TICKETS_TECNICO) & (conteo < 10)).sum()} grupos")
print(f"      < {MIN_TICKETS_TECNICO}            : {(conteo < MIN_TICKETS_TECNICO).sum()} grupos")

sin_minimo = conteo[conteo < MIN_TICKETS_TECNICO]
if len(sin_minimo):
    print(f"\n    Sin mínimo técnico para entrenar ({len(sin_minimo)}):")
    for nombre, cnt in sin_minimo.items():
        print(f"      - {nombre}: {cnt} ticket(s)")

grupos_entrenables = conteo[conteo >= MIN_TICKETS_TECNICO].index
antes_filtro = len(data)
data_train = data[data[COL_GRUPO].isin(grupos_entrenables)].reset_index(drop=True)
print(f"\n    Tickets para entrenar: {len(data_train):,}  (apartados: {antes_filtro - len(data_train):,})")

le = LabelEncoder()
y_encoded = le.fit_transform(data_train[COL_GRUPO].values)
print(f"    Grupos entrenables: {len(le.classes_)}")


# =============================================================================
# 6. SPLIT (por índices, para conservar metadatos del test en el baseline)
# =============================================================================

idx_train, idx_test = train_test_split(
    np.arange(len(data_train)),
    test_size=TEST_SIZE,
    random_state=RANDOM_STATE,
    stratify=y_encoded
)

X_train, X_test = data_train["texto"].values[idx_train], data_train["texto"].values[idx_test]
y_train, y_test = y_encoded[idx_train], y_encoded[idx_test]
meta_train = data_train.iloc[idx_train]
meta_test  = data_train.iloc[idx_test]

print(f"\n[6/8] Split realizado:")
print(f"    Train: {len(X_train):,} | Test: {len(X_test):,}")


# =============================================================================
# 7. EMBEDDINGS (una sola vez) + ENTRENAMIENTO + FILTRO POR CONFIANZA
# =============================================================================

print(f"\n[7/8] Generando embeddings y entrenando...")

device = "cuda" if torch.cuda.is_available() else "cpu"

embedder = SentenceTransformer(EMBEDDING_MODEL)
embedder = embedder.to(device)
print(f"    Dispositivo: {device.upper()}")

print("    Generando embeddings de entrenamiento...")
X_train_emb = embedder.encode(
    X_train.tolist(),
    batch_size=BATCH_SIZE,
    show_progress_bar=True,
    device=device,
    convert_to_numpy=True
)

print("    Generando embeddings de test...")
X_test_emb = embedder.encode(
    X_test.tolist(),
    batch_size=BATCH_SIZE,
    show_progress_bar=True,
    device=device,
    convert_to_numpy=True
)

print(f"    Shape embeddings: {X_train_emb.shape}")

# ---- Primera pasada: todos los grupos entrenables ---------------------------
print("    Entrenando clasificador (primera pasada)...")
clf_1 = crear_clasificador()
clf_1.fit(X_train_emb, y_train)

y_pred_1 = clf_1.predict(X_test_emb)
acc_1  = accuracy_score(y_test, y_pred_1)
f1_w_1 = f1_score(y_test, y_pred_1, average="weighted")
f1_m_1 = f1_score(y_test, y_pred_1, average="macro")
print(f"    Primera pasada -> Accuracy: {acc_1:.4f} | F1 Macro: {f1_m_1:.4f}")

n_clases = len(le.classes_)
f1_por_clase = f1_score(
    y_test, y_pred_1,
    labels=np.arange(n_clases), average=None, zero_division=0
)
soporte_test = np.bincount(y_test, minlength=n_clases)

idx_confiables = np.where(f1_por_clase >= UMBRAL_F1_CONFIANZA)[0]
idx_baja_conf  = np.where(f1_por_clase <  UMBRAL_F1_CONFIANZA)[0]

if len(idx_confiables) == 0:
    raise ValueError(
        f"Ningún grupo alcanzó F1 >= {UMBRAL_F1_CONFIANZA}. Baja el umbral o revisa los datos."
    )

info_baja_confianza = {
    le.classes_[i]: {"f1": round(float(f1_por_clase[i]), 4), "soporte_test": int(soporte_test[i])}
    for i in idx_baja_conf
}
print(f"    Grupos con confianza suficiente: {len(idx_confiables)} | "
      f"descartados por baja confianza: {len(idx_baja_conf)}")

if len(idx_baja_conf) == 0:
    clf, le_final = clf_1, le
    y_train_f, y_test_f = y_train, y_test
    X_test_f = X_test_emb
    meta_train_f, meta_test_f = meta_train, meta_test
else:
    print("    Reentrenando solo con los grupos confiables...")
    nombres_ok = le.classes_[idx_confiables]
    mask_tr = np.isin(y_train, idx_confiables)
    mask_te = np.isin(y_test,  idx_confiables)

    le_final = LabelEncoder().fit(nombres_ok)
    y_train_f = le_final.transform(le.inverse_transform(y_train[mask_tr]))
    y_test_f  = le_final.transform(le.inverse_transform(y_test[mask_te]))
    X_train_f = X_train_emb[mask_tr]
    X_test_f  = X_test_emb[mask_te]
    meta_train_f = meta_train[mask_tr]
    meta_test_f  = meta_test[mask_te]

    clf = crear_clasificador()
    clf.fit(X_train_f, y_train_f)


# =============================================================================
# 8. EVALUACIÓN
# =============================================================================

print(f"\n[8/8] Evaluando modelo final...")

y_pred = clf.predict(X_test_f)

acc  = accuracy_score(y_test_f, y_pred)
f1_w = f1_score(y_test_f, y_pred, average="weighted")
f1_m = f1_score(y_test_f, y_pred, average="macro")

proba = clf.predict_proba(X_test_f)
top3_idx = np.argsort(proba, axis=1)[:, -3:]
top3 = float(np.mean([y in idx for y, idx in zip(y_test_f, top3_idx)]))

# Baseline: grupo más frecuente por (cliente, categoría, subcategoría)
llaves = [COL_CLIENTE, COL_CATEGORIA, COL_SUBCAT]
moda_global = meta_train_f[COL_GRUPO].mode().iloc[0]
moda_combo = meta_train_f.groupby(llaves)[COL_GRUPO].agg(lambda s: s.mode().iloc[0])
pred_baseline = [
    moda_combo.get(k, moda_global)
    for k in zip(meta_test_f[COL_CLIENTE], meta_test_f[COL_CATEGORIA], meta_test_f[COL_SUBCAT])
]
real_nombres = le_final.inverse_transform(y_test_f)
acc_baseline = float(np.mean(np.array(pred_baseline) == real_nombres))

cobertura_test = len(y_test_f) / len(y_test)

print("\n" + "=" * 60)
print("  RESULTADOS (solo grupos que el modelo predice)")
print("=" * 60)
print(f"  Accuracy   : {acc:.4f}  ({acc*100:.1f}%)")
print(f"  Top-3      : {top3:.4f}")
print(f"  F1 Weighted: {f1_w:.4f}")
print(f"  F1 Macro   : {f1_m:.4f}")
print(f"  Baseline (moda por cliente+categoría+subcat): {acc_baseline:.4f}")
print(f"  Clases predichas / en catálogo : {len(le_final.classes_)} / {len(catalogo_grupos_activos)}")
print(f"  Cobertura de tickets de test: {cobertura_test*100:.1f}%")
print("=" * 60)

print("\nReporte por grupo:")
print(classification_report(y_test_f, y_pred, target_names=le_final.classes_, zero_division=0))


# =============================================================================
# GRUPOS IGNORADOS (no entrenados)
# =============================================================================

clases_entrenadas = set(le_final.classes_)
grupos_ignorados = {}
for nombre in catalogo_grupos_activos:
    if nombre in clases_entrenadas:
        continue
    tickets = int(conteo.get(nombre, 0))
    if nombre in info_baja_confianza:
        motivo = "baja_confianza"
        extra = info_baja_confianza[nombre]
    elif tickets > 0:
        motivo = "sin_minimo_tecnico"
        extra = {}
    else:
        motivo = "sin_tickets"
        extra = {}
    grupos_ignorados[nombre] = {"tickets": tickets, "motivo": motivo, **extra}

print(f"\nGrupos del catálogo ignorados por el modelo: {len(grupos_ignorados)}")

with open(f"{MODEL_OUTPUT_DIR}grupos_ignorados.json", "w", encoding="utf-8") as f:
    json.dump(grupos_ignorados, f, ensure_ascii=False, indent=2)
print(f"Reporte exportado: {MODEL_OUTPUT_DIR}grupos_ignorados.json")


# =============================================================================
# GUARDAR MODELO
# =============================================================================

version      = datetime.now().strftime("%Y%m%d_%H%M")
nombre_model = f"{MODEL_OUTPUT_DIR}modelo_grupo_{version}.pkl"

joblib.dump(
    {
        "embedding_model_name"    : EMBEDDING_MODEL,
        "classifier"              : clf,
        "label_encoder"           : le_final,
        # Formato del texto de entrada (la API debe construirlo igual)
        "formato_texto"           : "[CLIENTE][TIPO][CATEGORIA][SUBCATEGORIA] titulo",
        "usar_titulo"             : USAR_TITULO,
        "sin_subcategoria"        : SIN_SUBCATEGORIA,
        # Mapas de apoyo para la API
        "mapa_cliente_grupos"     : mapa_cliente_grupos,      # cliente → {grupo: n_tickets}
        "mapa_padre_grupos"       : mapa_padre_grupos,        # categoría → {grupo: n_tickets}
        "catalogo_grupos_activos" : catalogo_grupos_activos,
        "mapa_grupo_nombre_id"    : mapa_grupo_nombre_id,     # nombre grupo → UUID
        # Qué predice realmente el modelo y qué quedó fuera
        "clases_entrenadas"       : sorted(clases_entrenadas),
        "grupos_ignorados"        : grupos_ignorados,
        "version"                 : version,
        "metricas": {
            "accuracy"            : round(acc,  4),
            "top3_accuracy"       : round(top3, 4),
            "baseline_accuracy"   : round(acc_baseline, 4),
            "f1_weighted"         : round(f1_w, 4),
            "f1_macro"            : round(f1_m, 4),
            "n_clases"            : len(le_final.classes_),
            "n_clases_catalogo"   : len(catalogo_grupos_activos),
            "cobertura_test"      : round(cobertura_test, 4),
            "umbral_f1_confianza" : UMBRAL_F1_CONFIANZA,
            "primera_pasada"      : {
                "accuracy"   : round(acc_1, 4),
                "f1_weighted": round(f1_w_1, 4),
                "f1_macro"   : round(f1_m_1, 4),
                "n_clases"   : n_clases,
            },
            "n_train"             : len(y_train_f),
            "n_test"              : len(y_test_f),
        }
    },
    nombre_model
)

print(f"\nModelo guardado: {nombre_model}")
print("Listo.\n")