import { useEffect, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { Button } from "../components/ui/Button";

// ---------- Tipos (espejo de errores_auto.py) ----------

interface ErrorAuto {
  id: number;
  prediccion_id: string | null;
  incidente_codigo: string | null;
  incident_title: string | null;
  cliente_nombre: string | null;
  tipo: string | null;
  categoria: string | null;
  subcategoria: string | null;
  paso: string | null;
  mensaje_error: string | null;
  fecha_deteccion: string;
  notificado: boolean | null;
  fecha_notificado: string | null;
}

interface ListadoErrores {
  total: number;
  items: ErrorAuto[];
}

interface PasoResumen {
  paso: string;
  total: number;
  sin_notificar: number;
}

interface ResumenErrores {
  total: number;
  sin_notificar: number;
  notificados: number;
  ultima_deteccion: string | null;
  por_paso: PasoResumen[];
}

type Estado = "sin_notificar" | "notificados" | "todos";

// ---------- Constantes y helpers ----------

const LIMITE = 25;

const ESTADOS: { id: Estado; etiqueta: string }[] = [
  { id: "sin_notificar", etiqueta: "Sin notificar" },
  { id: "notificados", etiqueta: "Notificados" },
  { id: "todos", etiqueta: "Todos" },
];

// Pasos que registra la automatización. Si aparece uno nuevo se muestra tal cual viene.
const PASOS: Record<string, string> = {
  sesion: "Inicio de sesión",
  busqueda: "Búsqueda",
  busqueda_resultados: "Resultados de búsqueda",
  abrir_ticket: "Abrir ticket",
  modo_edicion: "Modo edición",
  tipo: "Tipo",
  categoria: "Categoría",
  informacion_adicional: "Información adicional",
  guardado: "Guardado",
  sin_paso: "Sin paso",
};

const nombrePaso = (p: string | null) => (p ? (PASOS[p] ?? p) : "Sin paso");

const num = (n: number | null | undefined) => (n ?? 0).toLocaleString("es-MX");

const fechaHora = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleString("es-MX", {
        day: "2-digit",
        month: "short",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";

// ---------- Pantalla ----------

export default function ErroresAuto() {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  const [estado, setEstado] = useState<Estado>("sin_notificar");
  const [paso, setPaso] = useState<string | null>(null);
  const [busquedaInput, setBusquedaInput] = useState("");
  const [busqueda, setBusqueda] = useState("");
  const [pagina, setPagina] = useState(0);
  const [seleccion, setSeleccion] = useState<Set<number>>(new Set());
  const [abierto, setAbierto] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  // La búsqueda espera un momento después de dejar de escribir antes de consultar.
  useEffect(() => {
    const t = setTimeout(() => {
      setBusqueda(busquedaInput.trim());
      setPagina(0);
      setSeleccion(new Set());
    }, 350);
    return () => clearTimeout(t);
  }, [busquedaInput]);

  const reiniciarVista = () => {
    setPagina(0);
    setSeleccion(new Set());
    setAbierto(null);
  };

  const resumen = useQuery({
    queryKey: ["errores-auto", "resumen"],
    queryFn: () => api.get<ResumenErrores>("/errores-auto/resumen", token),
  });

  const { data, isLoading, isError } = useQuery({
    queryKey: ["errores-auto", "lista", estado, paso, busqueda, pagina],
    queryFn: () => {
      const params = new URLSearchParams({
        estado,
        limit: String(LIMITE),
        offset: String(pagina * LIMITE),
      });
      if (paso) params.set("paso", paso);
      if (busqueda) params.set("buscar", busqueda);
      return api.get<ListadoErrores>(`/errores-auto?${params.toString()}`, token);
    },
    placeholderData: keepPreviousData,
  });

  const notificadoMutation = useMutation({
    mutationFn: (v: { ids: number[]; notificado: boolean }) =>
      api.post<{ actualizados: number[] }>("/errores-auto/notificado", v, token),
    onSuccess: () => {
      setError(null);
      setSeleccion(new Set());
      // Invalida lista y resumen a la vez (ambos cuelgan de "errores-auto").
      queryClient.invalidateQueries({ queryKey: ["errores-auto"] });
    },
    onError: (err) =>
      setError(err instanceof ApiError ? err.message : "No se pudo actualizar el estado."),
  });

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const desde = total === 0 ? 0 : pagina * LIMITE + 1;
  const hasta = Math.min(total, (pagina + 1) * LIMITE);

  const todosMarcados = items.length > 0 && items.every((i) => seleccion.has(i.id));

  const alternarTodos = () => {
    setSeleccion(todosMarcados ? new Set() : new Set(items.map((i) => i.id)));
  };

  const alternarUno = (id: number) => {
    setSeleccion((prev) => {
      const sig = new Set(prev);
      if (sig.has(id)) sig.delete(id);
      else sig.add(id);
      return sig;
    });
  };

  const r = resumen.data;

  return (
    <div className="space-y-6">
      <header>
        <h2 className="text-lg font-semibold">Errores de la automatización</h2>
        <p className="mt-1 max-w-2xl text-sm text-muted">
          Tickets que la automatización no pudo procesar en Proactivanet. El flujo de n8n envía por
          correo los que están sin notificar; «Reenviar aviso» deja un error otra vez sin notificar
          para que se incluya en el siguiente correo.
        </p>
      </header>

      {resumen.isError && <p className="text-sm text-danger">No se pudo cargar el resumen.</p>}

      {r && (
        <section className="flex flex-wrap items-end gap-x-10 gap-y-3 border border-line bg-panel px-5 py-5">
          <div>
            <p className="font-mono text-4xl text-paper">{num(r.sin_notificar)}</p>
            <p className="mt-1 text-sm text-muted">sin notificar</p>
          </div>
          <div>
            <p className="font-mono text-2xl text-paper">{num(r.notificados)}</p>
            <p className="mt-1 text-sm text-muted">notificados</p>
          </div>
          <div>
            <p className="font-mono text-2xl text-paper">{num(r.total)}</p>
            <p className="mt-1 text-sm text-muted">en total</p>
          </div>
          <p className="ml-auto text-xs text-muted">
            Última detección: {fechaHora(r.ultima_deteccion)}
          </p>
        </section>
      )}

      {/* Filtros */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex gap-1">
            {ESTADOS.map((e) => (
              <Chip
                key={e.id}
                activo={estado === e.id}
                onClick={() => {
                  setEstado(e.id);
                  reiniciarVista();
                }}
              >
                {e.etiqueta}
              </Chip>
            ))}
          </div>
          <input
            type="search"
            value={busquedaInput}
            onChange={(e) => setBusquedaInput(e.target.value)}
            placeholder="Buscar por ticket, título o mensaje"
            aria-label="Buscar errores"
            className="ml-auto w-72 max-w-full border border-line bg-panel px-3 py-1.5 text-sm text-paper placeholder:text-muted"
          />
        </div>

        {r && r.por_paso.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            <Chip
              activo={paso === null}
              onClick={() => {
                setPaso(null);
                reiniciarVista();
              }}
            >
              Todos los pasos
            </Chip>
            {r.por_paso.map((p) => (
              <Chip
                key={p.paso}
                activo={paso === p.paso}
                onClick={() => {
                  setPaso(paso === p.paso ? null : p.paso);
                  reiniciarVista();
                }}
              >
                {nombrePaso(p.paso)}
              </Chip>
            ))}
          </div>
        )}
      </section>

      {/* Acciones sobre la selección */}
      {seleccion.size > 0 && (
        <div className="flex flex-wrap items-center gap-3 border border-line bg-panel px-4 py-2.5">
          <p className="text-sm text-paper">
            {seleccion.size} {seleccion.size === 1 ? "seleccionado" : "seleccionados"}
          </p>
          <Button
            variant="ghost"
            disabled={notificadoMutation.isPending}
            onClick={() => notificadoMutation.mutate({ ids: [...seleccion], notificado: true })}
          >
            Marcar notificados
          </Button>
          <Button
            variant="ghost"
            disabled={notificadoMutation.isPending}
            onClick={() => notificadoMutation.mutate({ ids: [...seleccion], notificado: false })}
          >
            Reenviar aviso
          </Button>
          <button
            type="button"
            onClick={() => setSeleccion(new Set())}
            className="ml-auto text-xs text-muted hover:text-paper"
          >
            Quitar selección
          </button>
        </div>
      )}

      {error && <p className="text-sm text-danger">{error}</p>}
      {isError && <p className="text-sm text-danger">No se pudo cargar la lista de errores.</p>}

      {/* Lista */}
      <section>
        <div className="border border-line bg-panel">
          {items.length > 0 && (
            <label className="flex items-center gap-3 border-b border-line px-4 py-2 text-xs text-muted">
              <input type="checkbox" checked={todosMarcados} onChange={alternarTodos} />
              Seleccionar los de esta página
            </label>
          )}

          <div className="divide-y divide-line">
            {isLoading && <p className="px-4 py-6 text-center text-sm text-muted">Cargando…</p>}

            {items.map((e) => (
              <FilaError
                key={e.id}
                e={e}
                marcado={seleccion.has(e.id)}
                abierto={abierto === e.id}
                ocupado={notificadoMutation.isPending}
                onMarcar={() => alternarUno(e.id)}
                onAbrir={() => setAbierto(abierto === e.id ? null : e.id)}
                onCambiarNotificado={(notificado) =>
                  notificadoMutation.mutate({ ids: [e.id], notificado })
                }
              />
            ))}

            {!isLoading && !isError && items.length === 0 && (
              <p className="px-4 py-6 text-center text-sm text-muted">
                {estado === "sin_notificar" && !paso && !busqueda
                  ? "No hay errores sin notificar."
                  : "No hay errores con estos filtros."}
              </p>
            )}
          </div>
        </div>

        {total > 0 && (
          <div className="mt-3 flex items-center justify-between">
            <p className="text-xs text-muted">
              {num(desde)}–{num(hasta)} de {num(total)}
            </p>
            <div className="flex gap-2">
              <Button
                variant="ghost"
                disabled={pagina === 0}
                onClick={() => {
                  setPagina((p) => p - 1);
                  setSeleccion(new Set());
                }}
              >
                Anterior
              </Button>
              <Button
                variant="ghost"
                disabled={hasta >= total}
                onClick={() => {
                  setPagina((p) => p + 1);
                  setSeleccion(new Set());
                }}
              >
                Siguiente
              </Button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}

// ---------- Piezas ----------

function Chip({
  activo,
  onClick,
  children,
}: {
  activo: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={activo}
      className={`border px-2.5 py-1 text-xs ${
        activo ? "border-line text-paper" : "border-transparent text-muted hover:text-paper"
      }`}
    >
      {children}
    </button>
  );
}

function FilaError({
  e,
  marcado,
  abierto,
  ocupado,
  onMarcar,
  onAbrir,
  onCambiarNotificado,
}: {
  e: ErrorAuto;
  marcado: boolean;
  abierto: boolean;
  ocupado: boolean;
  onMarcar: () => void;
  onAbrir: () => void;
  onCambiarNotificado: (notificado: boolean) => void;
}) {
  const notificado = e.notificado === true;

  return (
    <div>
      <div className="flex items-start gap-3 px-4 py-3">
        <input
          type="checkbox"
          checked={marcado}
          onChange={onMarcar}
          aria-label={`Seleccionar ${e.incidente_codigo ?? e.id}`}
          className="mt-1"
        />

        <button
          type="button"
          onClick={onAbrir}
          aria-expanded={abierto}
          className="min-w-0 flex-1 text-left"
        >
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm text-paper">{e.incidente_codigo ?? "(sin código)"}</span>
            <span className="border border-line px-1.5 py-0.5 text-xs text-muted">
              {nombrePaso(e.paso)}
            </span>
          </span>
          <span className="mt-0.5 block truncate text-xs text-muted">
            {e.incident_title || "(sin título)"} · {e.cliente_nombre ?? "cliente desconocido"}
          </span>
          {!abierto && (
            <span className="mt-0.5 block truncate text-xs text-muted">
              {e.mensaje_error ?? "(sin mensaje)"}
            </span>
          )}
        </button>

        <div className="shrink-0 text-right">
          <p className="text-xs text-muted">{fechaHora(e.fecha_deteccion)}</p>
          <p className={`mt-0.5 text-xs ${notificado ? "text-muted" : "text-paper"}`}>
            {notificado ? "Notificado" : "Sin notificar"}
          </p>
        </div>

        <Button variant="ghost" disabled={ocupado} onClick={() => onCambiarNotificado(!notificado)}>
          {notificado ? "Reenviar aviso" : "Marcar notificado"}
        </Button>
      </div>

      {abierto && (
        <div className="space-y-3 border-t border-line px-4 py-3 pl-11">
          <div>
            <p className="text-xs text-muted">Mensaje de error</p>
            <pre className="mt-1 whitespace-pre-wrap break-words font-mono text-xs text-paper">
              {e.mensaje_error ?? "(sin mensaje)"}
            </pre>
          </div>

          <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-xs">
            <dt className="text-muted">Tipo</dt>
            <dd className="text-paper">{e.tipo || "—"}</dd>
            <dt className="text-muted">Categoría</dt>
            <dd className="text-paper">{e.categoria || "—"}</dd>
            <dt className="text-muted">Subcategoría</dt>
            <dd className="text-paper">{e.subcategoria || "—"}</dd>
            {e.fecha_notificado && (
              <>
                <dt className="text-muted">Notificado el</dt>
                <dd className="text-paper">{fechaHora(e.fecha_notificado)}</dd>
              </>
            )}
          </dl>
        </div>
      )}
    </div>
  );
}