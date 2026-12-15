import { useEffect, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { Button } from "../components/ui/Button";

// ---------- Tipos ----------

type Dimension = "tipo" | "categoria" | "subcategoria" | "grupo";
const DIMENSIONES: Dimension[] = ["tipo", "categoria", "subcategoria", "grupo"];

const ETIQUETAS: Record<Dimension, string> = {
  tipo: "Tipo",
  categoria: "Categoría",
  subcategoria: "Subcategoría",
  grupo: "Grupo",
};

interface Prediccion {
  id: string;
  code: string | null;
  incident_title: string | null;
  description: string | null;
  cliente_nombre: string | null;
  tipo_predicho: string | null;
  tipo_confianza: number | string | null;
  tipo_modelo_version: string | null;
  tipo_revision: string | null;
  categoria_predicha: string | null;
  categoria_confianza: number | string | null;
  categoria_modelo_version: string | null;
  categoria_revision: string | null;
  subcategoria_predicha: string | null;
  subcategoria_confianza: number | string | null;
  subcategoria_modelo_version: string | null;
  subcategoria_revision: string | null;
  grupo_predicho: string | null;
  grupo_confianza: number | string | null;
  grupo_modelo_version: string | null;
  grupo_revision: string | null;
  notificado: boolean | null;
  fecha_creacion: string;
  fecha_actualizacion: string | null;
  n_correcciones: number;
}

interface HistorialResponse {
  total: number;
  page: number;
  page_size: number;
  items: Prediccion[];
}

type Estado = "todas" | "pendientes" | "revisadas" | "automaticas";

const ESTADOS: { id: Estado; etiqueta: string }[] = [
  { id: "todas", etiqueta: "Todas" },
  { id: "pendientes", etiqueta: "Pendientes" },
  { id: "revisadas", etiqueta: "Revisadas" },
  { id: "automaticas", etiqueta: "Automáticas" },
];

const PAGE_SIZE = 20;

// ---------- Helpers ----------

const CAMPOS: Record<
  Dimension,
  {
    valor: keyof Prediccion;
    confianza: keyof Prediccion;
    revision: keyof Prediccion;
    modelo: keyof Prediccion;
  }
> = {
  tipo: {
    valor: "tipo_predicho",
    confianza: "tipo_confianza",
    revision: "tipo_revision",
    modelo: "tipo_modelo_version",
  },
  categoria: {
    valor: "categoria_predicha",
    confianza: "categoria_confianza",
    revision: "categoria_revision",
    modelo: "categoria_modelo_version",
  },
  subcategoria: {
    valor: "subcategoria_predicha",
    confianza: "subcategoria_confianza",
    revision: "subcategoria_revision",
    modelo: "subcategoria_modelo_version",
  },
  grupo: {
    valor: "grupo_predicho",
    confianza: "grupo_confianza",
    revision: "grupo_revision",
    modelo: "grupo_modelo_version",
  }
};

function datosDimension(p: Prediccion, d: Dimension) {
  const c = CAMPOS[d];
  return {
    valor: p[c.valor] as string | null,
    confianza: p[c.confianza] as number | string | null,
    revision: p[c.revision] as string | null,
    modelo: p[c.modelo] as string | null,
  };
}

function formatearConfianza(valor: number | string | null): string {
  if (valor === null || valor === undefined) return "—";
  const n = Number(valor);
  return Number.isNaN(n) ? "—" : `${(n * 100).toFixed(0)}%`;
}

// La subcategoría vacía o "/" significa "sin subcategoría"
function valorAMostrar(d: Dimension, valor: string | null): string {
  if (d === "subcategoria" && (!valor || valor === "/")) return "Sin subcategoría (/)";
  return valor || "—";
}

function textoRevision(revision: string | null): string {
  switch (revision) {
    case "pendiente":
      return "pendiente de revisión";
    case "NA":
      return "aceptada automáticamente";
    case "confirmado":
      return "confirmada";
    case "corregido":
      return "corregida";
    default:
      return revision ?? "sin predicción";
  }
}

function etiquetaCorta(revision: string | null): string {
  switch (revision) {
    case "pendiente":
      return "por revisar";
    case "NA":
      return "auto";
    case "confirmado":
      return "confirmada";
    case "corregido":
      return "corregida";
    default:
      return "";
  }
}

const fechaHora = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleString("es-MX", {
        day: "2-digit",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";

// ---------- Pantalla ----------

export default function HistorialPantalla() {
  const { token, logout, usuario } = useAuth();
  const esAdmin = usuario?.role === "admin";
  const puedeMarcar = usuario?.role === "admin" || usuario?.role === "revisor";
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [busqueda, setBusqueda] = useState("");
  const [q, setQ] = useState("");
  const [estado, setEstado] = useState<Estado>("todas");
  const [page, setPage] = useState(1);

  const [detalle, setDetalle] = useState<Prediccion | null>(null);
  const [porEliminar, setPorEliminar] = useState<Prediccion | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Debounce de la búsqueda: espera a que el usuario deje de escribir
  useEffect(() => {
    const t = setTimeout(() => {
      setQ(busqueda.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(t);
  }, [busqueda]);

  const { data, isLoading, isError, isFetching } = useQuery({
    queryKey: ["historial", q, estado, page],
    queryFn: () => {
      const params = new URLSearchParams({
        estado,
        page: String(page),
        page_size: String(PAGE_SIZE),
      });
      if (q) params.set("q", q);
      return api.get<HistorialResponse>(`/historial?${params.toString()}`, token);
    },
    placeholderData: keepPreviousData,
  });

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const totalPaginas = Math.max(1, Math.ceil(total / PAGE_SIZE));

  // Si se borra el último elemento de la última página, retrocede una
  useEffect(() => {
    if (data && data.items.length === 0 && page > 1) setPage((p) => p - 1);
  }, [data, page]);

  function refrescar() {
    queryClient.invalidateQueries({ queryKey: ["historial"] });
    queryClient.invalidateQueries({ queryKey: ["predicciones-pending"] });
    queryClient.invalidateQueries({
      predicate: (query) => String(query.queryKey[0]).startsWith("metricas-"),
    });
  }

  function manejarError(err: unknown, porDefecto: string) {
    if (err instanceof ApiError && err.status === 401) {
      setError("Tu sesión expiró. Inicia sesión de nuevo.");
      logout?.();
      navigate("/login");
      return;
    }
    setError(err instanceof ApiError ? err.message : porDefecto);
  }

  const pendienteMutation = useMutation({
    mutationFn: ({ id, dimensiones }: { id: string; dimensiones: Dimension[] }) =>
      api.post<{ status: string; campos_actualizados: Dimension[] }>(
        `/historial/${id}/pendiente`,
        { dimensiones },
        token
      ),
    onMutate: () => {
      setError(null);
      setAviso(null);
    },
    onSuccess: (res, { id }) => {
      const p = items.find((x) => x.id === id);
      const campos = (res?.campos_actualizados ?? []).map((d) => ETIQUETAS[d]).join(", ");
      setAviso(`${p?.code ?? id}: marcada como pendiente de revisión (${campos}).`);
      setDetalle(null);
      refrescar();
    },
    onError: (err) => manejarError(err, "No se pudo marcar como pendiente."),
  });

  const eliminarMutation = useMutation({
    mutationFn: (id: string) =>
      api.delete<{ status: string; correcciones_eliminadas: number }>(`/historial/${id}`, token),
    onMutate: () => {
      setError(null);
      setAviso(null);
    },
    onSuccess: (_res, id) => {
      const p = items.find((x) => x.id === id);
      setAviso(`${p?.code ?? id}: predicción eliminada.`);
      setPorEliminar(null);
      setDetalle(null);
      refrescar();
    },
    onError: (err) => {
      setPorEliminar(null);
      manejarError(err, "No se pudo eliminar.");
    },
  });

  const ocupado = pendienteMutation.isPending || eliminarMutation.isPending;

  return (
    <div>
      <h2 className="text-lg font-semibold">Historial de predicciones</h2>
      <p className="mt-1 text-sm text-muted">
        {data ? `${total} predicciones${q || estado !== "todas" ? " con este filtro" : ""}` : "Cargando…"}
      </p>

      {/* Búsqueda y filtros */}
      <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
        <input
          type="search"
          value={busqueda}
          onChange={(e) => setBusqueda(e.target.value)}
          placeholder="Buscar por código, título, cliente o clasificación…"
          aria-label="Buscar predicciones"
          className="w-full max-w-md border border-line bg-panel px-3 py-1.5 text-sm text-paper placeholder:text-muted focus:outline-none"
        />
        <div className="flex gap-1">
          {ESTADOS.map((e) => (
            <button
              key={e.id}
              type="button"
              onClick={() => {
                setEstado(e.id);
                setPage(1);
              }}
              aria-pressed={estado === e.id}
              className={`px-2 py-0.5 text-xs ${
                estado === e.id ? "border border-line text-paper" : "text-muted hover:text-paper"
              }`}
            >
              {e.etiqueta}
            </button>
          ))}
        </div>
      </div>

      {aviso && (
        <p className="mt-4 border border-line bg-panel px-4 py-2 text-sm text-paper" role="status">
          {aviso}
        </p>
      )}
      {error && (
        <p className="mt-4 text-sm text-danger" role="alert">
          {error}
        </p>
      )}

      {isLoading && <p className="mt-6 text-sm text-muted">Cargando…</p>}
      {isError && <p className="mt-6 text-sm text-danger">No se pudo cargar el historial.</p>}

      <div
        className={`mt-6 divide-y divide-line border border-line bg-panel ${
          isFetching && !isLoading ? "opacity-70" : ""
        }`}
      >
        {items.map((p) => {
          const todasPendientes = DIMENSIONES.every(
            (d) => datosDimension(p, d).revision === "pendiente"
          );
          return (
            <div key={p.id} className="flex items-start gap-4 px-4 py-3">
              <div className="min-w-0 flex-1">
                <div className="flex items-baseline gap-3">
                  <p className="truncate font-mono text-sm text-paper">{p.code ?? p.id}</p>
                  <span className="shrink-0 text-xs text-muted">{fechaHora(p.fecha_creacion)}</span>
                </div>
                <p className="mt-0.5 truncate text-xs text-muted">
                  {p.incident_title || "(sin título)"}
                </p>
                <p className="mt-0.5 text-xs text-muted">
                  {p.cliente_nombre ?? "cliente desconocido"}
                </p>

                <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
                  {DIMENSIONES.map((d) => {
                    const { valor, confianza, revision } = datosDimension(p, d);
                    const corta = etiquetaCorta(revision);
                    return (
                      <div key={d} className="contents">
                        <dt className="text-muted">{ETIQUETAS[d]}</dt>
                        <dd className="min-w-0 truncate text-paper">
                          {valorAMostrar(d, valor)}
                          <span className="ml-2 text-muted">
                            {formatearConfianza(confianza)}
                            {corta ? ` · ${corta}` : ""}
                          </span>
                        </dd>
                      </div>
                    );
                  })}
                </dl>
              </div>

              <div className="flex shrink-0 items-center gap-2">
                <Button variant="ghost" disabled={ocupado} onClick={() => setDetalle(p)}>
                  Ver
                </Button>
                {puedeMarcar && (
                  <Button
                    variant="ghost"
                    disabled={ocupado || todasPendientes}
                    onClick={() =>
                      pendienteMutation.mutate({ id: p.id, dimensiones: [...DIMENSIONES] })
                    }
                    title={
                      todasPendientes
                        ? "Ya está pendiente en las tres dimensiones"
                        : "Marcar las tres dimensiones como pendientes"
                    }
                  >
                    Marcar pendiente
                  </Button>
                )}
                {esAdmin && (
                  <Button variant="ghost" disabled={ocupado} onClick={() => setPorEliminar(p)}>
                    Eliminar
                  </Button>
                )}
              </div>
            </div>
          );
        })}
        {items.length === 0 && !isLoading && (
          <p className="px-4 py-6 text-center text-sm text-muted">
            {q || estado !== "todas"
              ? "Ninguna predicción coincide con el filtro."
              : "Todavía no hay predicciones."}
          </p>
        )}
      </div>

      {/* Paginación */}
      {total > PAGE_SIZE && (
        <div className="mt-4 flex items-center justify-between text-sm text-muted">
          <span>
            Página {page} de {totalPaginas}
          </span>
          <div className="flex gap-2">
            <Button variant="ghost" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
              Anterior
            </Button>
            <Button
              variant="ghost"
              disabled={page >= totalPaginas}
              onClick={() => setPage((p) => p + 1)}
            >
              Siguiente
            </Button>
          </div>
        </div>
      )}

      {detalle && (
        <DetalleDialog
          p={detalle}
          ocupado={ocupado}
          esAdmin={esAdmin}
          puedeMarcar={puedeMarcar}
          onCerrar={() => setDetalle(null)}
          onMarcar={(dimensiones) => pendienteMutation.mutate({ id: detalle.id, dimensiones })}
          onEliminar={() => setPorEliminar(detalle)}
        />
      )}

      {porEliminar && (
        <EliminarDialog
          p={porEliminar}
          ocupado={eliminarMutation.isPending}
          onCancelar={() => setPorEliminar(null)}
          onConfirmar={() => eliminarMutation.mutate(porEliminar.id)}
        />
      )}
    </div>
  );
}

// ---------- Dialogo: resumen de la predicción ----------

function DetalleDialog({
  p,
  ocupado,
  esAdmin,
  puedeMarcar,
  onCerrar,
  onMarcar,
  onEliminar,
}: {
  p: Prediccion;
  ocupado: boolean;
  esAdmin: boolean;
  puedeMarcar: boolean;
  onCerrar: () => void;
  onMarcar: (dimensiones: Dimension[]) => void;
  onEliminar: () => void;
}) {
  const [seleccion, setSeleccion] = useState<Dimension[]>(() =>
    DIMENSIONES.filter((d) => datosDimension(p, d).revision !== "pendiente")
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !ocupado) onCerrar();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ocupado, onCerrar]);

  function alternar(d: Dimension) {
    setSeleccion((s) => (s.includes(d) ? s.filter((x) => x !== d) : [...s, d]));
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      onClick={() => !ocupado && onCerrar()}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="detalle-titulo"
        className="max-h-full w-full max-w-lg overflow-y-auto border border-line bg-panel p-5"
        onClick={(e) => e.stopPropagation()}
      >
        <h3 id="detalle-titulo" className="text-base font-semibold">
          Resumen de la predicción
        </h3>
        <p className="mt-1 font-mono text-sm text-paper">{p.code ?? p.id}</p>
        <p className="mt-0.5 text-xs text-muted">{p.incident_title || "(sin título)"}</p>
        <p className="mt-0.5 text-xs text-muted">
          {p.cliente_nombre ?? "cliente desconocido"} · creada {fechaHora(p.fecha_creacion)}
          {p.fecha_actualizacion ? ` · actualizada ${fechaHora(p.fecha_actualizacion)}` : ""}
        </p>

        <div className="mt-3 border border-line p-3">
          <p className="text-xs uppercase text-muted">Descripción</p>
          <p className="mt-1.5 max-h-32 overflow-y-auto whitespace-pre-wrap break-words text-sm text-paper">
            {p.description?.trim() || "(sin descripción)"}
          </p>
        </div>

        <dl className="mt-3 divide-y divide-line border border-line text-sm">
          {DIMENSIONES.map((d) => {
            const { valor, confianza, revision, modelo } = datosDimension(p, d);
            const yaPendiente = revision === "pendiente";
            return (
              <div key={d} className="grid grid-cols-[7rem_1fr_auto] items-start gap-3 px-3 py-2">
                <dt className="text-muted">{ETIQUETAS[d]}</dt>
                <dd className="min-w-0 text-paper">
                  <span className="break-words">{valorAMostrar(d, valor)}</span>
                  <span className="mt-0.5 block text-xs text-muted">
                    Confianza {formatearConfianza(confianza)} · {textoRevision(revision)}
                    {modelo ? ` · modelo ${modelo}` : ""}
                  </span>
                </dd>
                {puedeMarcar ? (
                  <label
                    className={`flex items-center gap-1.5 text-xs ${
                      yaPendiente ? "text-muted" : "text-paper"
                    }`}
                    title={yaPendiente ? "Ya está pendiente" : "Marcar como pendiente"}
                  >
                    <input
                      type="checkbox"
                      checked={seleccion.includes(d)}
                      disabled={ocupado || yaPendiente}
                      onChange={() => alternar(d)}
                    />
                    Pendiente
                  </label>
                ) : (
                  <span />
                )}
              </div>
            );
          })}
        </dl>

        <p className="mt-3 text-xs text-muted">
          {p.n_correcciones > 0
            ? `Tiene ${p.n_correcciones} corrección(es) registradas. `
            : ""}
          Marcar como pendiente la devuelve a la cola de revisión; no modifica el ticket en
          Proactivanet hasta que se vuelva a confirmar o corregir
        </p>

        <div className="mt-5 flex flex-wrap justify-between gap-2">
          {esAdmin ? (
            <Button variant="ghost" disabled={ocupado} onClick={onEliminar}>
              Eliminar
            </Button>
          ) : (
            <span />
          )}
          <div className="flex gap-2">
            <Button variant="ghost" disabled={ocupado} onClick={onCerrar}>
              Cerrar
            </Button>
            {puedeMarcar && (
              <Button
                disabled={ocupado || seleccion.length === 0}
                onClick={() => onMarcar(seleccion)}
              >
                {ocupado ? "Guardando…" : "Marcar como pendiente"}
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------- Diálogo: confirmar eliminación ----------

function EliminarDialog({
  p,
  ocupado,
  onCancelar,
  onConfirmar,
}: {
  p: Prediccion;
  ocupado: boolean;
  onCancelar: () => void;
  onConfirmar: () => void;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !ocupado) onCancelar();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [ocupado, onCancelar]);

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-black/60 p-4"
      onClick={() => !ocupado && onCancelar()}
    >
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="eliminar-titulo"
        className="w-full max-w-md border border-line bg-panel p-5"
        onClick={(e) => e.stopPropagation()}
      >
        <h3 id="eliminar-titulo" className="text-base font-semibold">
          Eliminar predicción
        </h3>
        <p className="mt-1 font-mono text-sm text-paper">{p.code ?? p.id}</p>
        <p className="mt-0.5 text-xs text-muted">{p.incident_title || "(sin título)"}</p>

        <p className="mt-4 text-sm text-muted">
          Esta acción no se puede deshacer. Se eliminarán también sus errores de automatización
          asociados
          {p.n_correcciones > 0
            ? ` y ${p.n_correcciones} corrección(es), que dejarán de contar en las métricas de acierto y en los datasets de reentrenamiento`
            : ""}
          . El ticket en Proactivanet no se modifica.
        </p>

        <div className="mt-5 flex justify-end gap-2">
          <Button variant="ghost" disabled={ocupado} onClick={onCancelar}>
            Cancelar
          </Button>
          <Button disabled={ocupado} onClick={onConfirmar}>
            {ocupado ? "Eliminando…" : "Eliminar"}
          </Button>
        </div>
      </div>
    </div>
  );
}