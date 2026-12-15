import pandas as pd
import os
from sqlalchemy import create_engine, text

DATABASE_URL = os.getenv("DATABASE_URL")

engine = create_engine(DATABASE_URL)

# =========================
# Rutas
# =========================

BASE_DATASET   = "../data/dataset-base-grupo.csv"
OUTPUT_DATASET = "../data/dataset-training-grupo.csv"

ENCODING = "utf-8-sig"

COLUMNAS_MODELO = ["Código", "Título", "Cliente", "Tipo", "Categoría", "Subcategoría", "Grupo"]


def obtener_min_feedback(engine, clave: str, default: int = 1) -> int:
    query = text("SELECT valor FROM ml_config WHERE clave = :clave")
    with engine.connect() as conn:
        row = conn.execute(query, {"clave": clave}).fetchone()

    if row is None:
        print(f"Advertencia: no existe la clave '{clave}' en ml_config, usando default={default}")
        return default

    return int(row.valor)


def limpiar_columna(serie: pd.Series) -> pd.Series:
    """Quita espacios sobrantes y convierte '/' (valor 'sin dato' de la API) en vacío."""
    s = serie.fillna("").astype(str).str.replace(r"\s+", " ", regex=True).str.strip()
    return s.mask(s == "", "").mask(s == "/", "")


MIN_FEEDBACK = obtener_min_feedback(engine, "min_feedback_grupo")
print("MIN_FEEDBACK configurado:", MIN_FEEDBACK)

print("Construyendo dataset de entrenamiento (grupo)...")

# =========================
# cargar dataset existente
# =========================

if os.path.exists(OUTPUT_DATASET):

    dataset_actual = pd.read_csv(OUTPUT_DATASET, sep=";", encoding=ENCODING, dtype=str)
    print("Dataset training actual:", len(dataset_actual))

elif os.path.exists(BASE_DATASET):

    dataset_actual = pd.read_csv(BASE_DATASET, sep=";", encoding=ENCODING, dtype=str)
    print("Dataset base cargado:", len(dataset_actual))

else:

    raise FileNotFoundError(
        f"No existe ni {OUTPUT_DATASET} ni {BASE_DATASET}. "
        "Coloca el export inicial de tickets (Código;Título;Cliente;Tipo;Categoría;Subcategoría;Grupo)."
    )

dataset_actual = dataset_actual[COLUMNAS_MODELO].fillna("")

dataset_final = dataset_actual
dataset_built = False

# =========================
# Cargar feedback
# =========================

query = """
SELECT
    c.id                                                        AS correccion_id,
    c.accion                                                    AS accion,
    COALESCE(p.code, 'FB-' || p.id)                             AS codigo,
    p.incident_title                                            AS titulo,
    p.cliente_nombre                                            AS cliente,
    COALESCE(ct.valor_corregido, p.tipo_predicho)               AS tipo,
    COALESCE(cc.valor_corregido, p.categoria_predicha)          AS categoria,
    COALESCE(cs.valor_corregido, p.subcategoria_predicha)       AS subcategoria,
    c.valor_corregido                                           AS grupo
FROM correcciones c
JOIN predicciones p       ON p.id = c.prediccion_id
LEFT JOIN correcciones ct ON ct.prediccion_id = p.id AND ct.campo = 'tipo'
LEFT JOIN correcciones cc ON cc.prediccion_id = p.id AND cc.campo = 'categoria'
LEFT JOIN correcciones cs ON cs.prediccion_id = p.id AND cs.campo = 'subcategoria'
WHERE c.campo = 'grupo'
  AND c.accion IN ('corregido', 'confirmado')
  AND c.used_for_training = false
"""

feedback_nuevo = pd.read_sql(query, engine)

print("Feedback nuevo disponible:", len(feedback_nuevo))
print(
    "  - confirmados:",
    len(feedback_nuevo[feedback_nuevo["accion"] == "confirmado"]),
    "| corregidos:",
    len(feedback_nuevo[feedback_nuevo["accion"] == "corregido"])
)

# =========================
# construir dataset
# =========================

feedback_final = pd.DataFrame({
    "Código":       feedback_nuevo["codigo"],
    "Título":       limpiar_columna(feedback_nuevo["titulo"]),
    "Cliente":      limpiar_columna(feedback_nuevo["cliente"]),
    "Tipo":         limpiar_columna(feedback_nuevo["tipo"]),
    "Categoría":    limpiar_columna(feedback_nuevo["categoria"]),
    "Subcategoría": limpiar_columna(feedback_nuevo["subcategoria"]),
    "Grupo":        limpiar_columna(feedback_nuevo["grupo"]),
})[COLUMNAS_MODELO]

mascara_valida = (
    (feedback_final["Cliente"]   != "") &
    (feedback_final["Tipo"]      != "") &
    (feedback_final["Categoría"] != "") &
    (feedback_final["Grupo"]     != "")
)

feedback_valido = feedback_final[mascara_valida]
descartados = len(feedback_final) - len(feedback_valido)

if descartados:
    print(f"Feedback descartado por datos incompletos (cliente/tipo/categoría/grupo): {descartados}")

if len(feedback_valido) >= MIN_FEEDBACK:

    print("Tickets agregados al entrenamiento:", len(feedback_valido))

    # dataset acumulativo
    dataset_final = pd.concat(
        [dataset_actual, feedback_valido],
        ignore_index=True
    )

    dataset_built = True
    update_query = text("""
        UPDATE correcciones
        SET used_for_training = true
        WHERE id = ANY(:ids) AND campo = 'grupo'
    """)

    correccion_ids_usadas = feedback_nuevo["correccion_id"].tolist()

    if correccion_ids_usadas:
        with engine.connect() as conn:
            conn.execute(update_query, {"ids": correccion_ids_usadas})
            conn.commit()

else:

    print(f"Feedback insuficiente ({len(feedback_valido)}/{MIN_FEEDBACK})")


# =========================
# eliminar duplicados
# =========================

dataset_final = dataset_final.drop_duplicates(subset=["Código"], keep="last")

print("Dataset final:", len(dataset_final))

# =========================
# guardar dataset acumulado
# =========================

dataset_final.to_csv(
    OUTPUT_DATASET,
    sep=";",
    index=False,
    encoding=ENCODING
)

print("Dataset de entrenamiento actualizado:", OUTPUT_DATASET)

# =========================
# bandera para n8n / API
# =========================

if dataset_built:
    print("DATASET_BUILT=true")
else:
    print("DATASET_BUILT=false")