import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { Button } from "../components/ui/Button";
import { useEffect, useState } from "react";

interface PrediccionPendiente {
  id: string;
  code: string | null;
  incident_title: string | null;
  description: string | null;
  cliente_nombre: string | null;
  tipo_predicho: string | null;
  tipo_confianza: number | string | null;
  tipo_revision: string | null;
  categoria_predicha: string | null;
  categoria_confianza: number | string | null;                        
  categoria_revision: string | null;
  subcategoria_predicha: string | null;
  subcategoria_confianza: number | string | null;
  subcategoria_revision: string | null;
  grupo_predicho: string | null;
  grupo_confianza: number | string | null;
  grupo_revision: string | null;
  fecha_creacion: string;
}

interface ConfirmarResponse {
  status: string;
  campos_actualizados?: string[];
  automatizacion?: "iniciada" | "omitida";
}

type Dimension = "tipo" | "categoria" | "subcategoria" | "grupo";
const DIMENSIONES: Dimension[] = ["tipo", "categoria", "subcategoria", "grupo"];

const ETIQUETAS: Record<Dimension, string> = {
  tipo: "Tipo",
  categoria: "Categoría",
  subcategoria: "Subcategoría",
  grupo: "Grupo",
};

function formatearConfianza(valor: number | string | null): string {
  if (valor === null || valor === undefined) return "—";
  const n = Number(valor);
  return Number.isNaN(n) ? "—" : `${(n * 100).toFixed(0)}%`;
}

function textoRevision(revision: string | null): string {
  switch (revision) {
    case "pendiente":
      return "pendiente de revisión";
    case "NA":
      return "aceptada automáticamente";
    case "confirmado":
      return "ya confirmada";
    case "corregido":
      return "ya corregida";
    default:
      return revision ?? "—";
  }
}


const CAMPOS: Record<
  Dimension,
  {
    valor: keyof PrediccionPendiente;
    confianza: keyof PrediccionPendiente;
    revision: keyof PrediccionPendiente;
  }
> = {
  tipo: { valor: "tipo_predicho", confianza: "tipo_confianza", revision: "tipo_revision" },
  categoria: { valor: "categoria_predicha", confianza: "categoria_confianza", revision: "categoria_revision" },
  subcategoria: { valor: "subcategoria_predicha", confianza: "subcategoria_confianza", revision: "subcategoria_revision" },
  grupo: { valor: "grupo_predicho", confianza: "grupo_confianza", revision: "grupo_revision" },
};

function datosDimension(t: PrediccionPendiente, d: Dimension) {
  const c = CAMPOS[d];
  return {
    valor: t[c.valor] as string | null,
    confianza: t[c.confianza] as number | string | null,
    revision: t[c.revision] as string | null,
  };
}

// La subcategoría vacía o "/" significa "sin subcategoría"
function valorAMostrar(d: Dimension, valor: string | null): string {
  if (d === "subcategoria" && (!valor || valor === "/")) return "Sin subcategoría (/)";
  return valor || "—";
}

export default function RevisionCola() {
  const { token, logout } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [errorId, setErrorId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [porConfirmar, setPorConfirmar] = useState<PrediccionPendiente | null>(null);

  const { data, isLoading, isError } = useQuery({
    queryKey: ["predicciones-pending"],
    queryFn: () =>
      api.get<{ total: number; tickets: PrediccionPendiente[] }>("/predicciones/pending", token),
  });

  const tickets = data?.tickets ?? [];

  const confirmarMutation = useMutation({
    mutationFn: (id: string) =>
      api.post<ConfirmarResponse>(`/predicciones/${id}/confirmar`, {}, token),
    onMutate: () => {
      setError(null);
      setErrorId(null);
      setAviso(null);
    },
    onSuccess: (res, id) => {
      const t = tickets.find((x) => x.id === id);
      const nombre = t?.code ?? id;

      if (res?.status === "sin cambios") {
        setAviso(`${nombre}: no había dimensiones pendientes por confirmar.`);
      } else if (res?.automatizacion === "omitida") {
        setAviso(`${nombre} confirmado. La automatización no se ejecutó.`);
      } else {
        setAviso(
          `${nombre} confirmado. La automatización se está ejecutando para guardar la clasificación en Proactivanet; si falla lo verás en "Errores de automatización".`
        );
      }
      setPorConfirmar(null);
      queryClient.invalidateQueries({ queryKey: ["predicciones-pending"] });
      queryClient.invalidateQueries({ queryKey: ["errores-auto"] });
    },
    onError: (err, id) => {
      setPorConfirmar(null);
      if (err instanceof ApiError && err.status === 401) {
        setError("Tu sesión expiró. Inicia sesión de nuevo.");
        logout?.();
        navigate("/login");
        return;
      }
      setErrorId(id);
      setError(err instanceof ApiError ? err.message : "No se pudo confirmar.");
    },
  });

  // Escape cierra el diálogo
  useEffect(() => {
    if (!porConfirmar) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !confirmarMutation.isPending) setPorConfirmar(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [porConfirmar, confirmarMutation.isPending]);


  return (
    <div>
      <h2 className="text-lg font-semibold">Cola de revisión</h2>
      <p className="mt-1 text-sm text-muted">
        {data ? `${data.total} predicciones pendientes` : "Cargando…"}
      </p>

      {confirmarMutation.isPending && !porConfirmar && (
        <p className="mt-4 text-sm text-muted" role="status">
          Confirmando y lanzando la automatización…
        </p>
      )}
      {aviso && !confirmarMutation.isPending && (
        <p className="mt-4 border border-line bg-panel px-4 py-2 text-sm text-paper" role="status">
          {aviso}
        </p>
      )}

      {isLoading && <p className="mt-6 text-sm text-muted">Cargando…</p>}
      {isError && <p className="mt-6 text-sm text-danger">No se pudo cargar la cola.</p>}

      <div className="mt-6 divide-y divide-line border border-line bg-panel">
        {tickets.map((t) => (
          <div key={t.id} className="flex items-start gap-4 px-4 py-3">
            <div className="min-w-0 flex-1">
              <p className="truncate font-mono text-sm text-paper">{t.code ?? t.id}</p>
              <p className="mt-0.5 truncate text-xs text-muted">{t.incident_title || "(sin título)"}</p>
              <p className="mt-0.5 text-xs text-muted">{t.cliente_nombre ?? "cliente desconocido"}</p>

              <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
                {DIMENSIONES .map((d) => {
                  const { valor, confianza, revision } = datosDimension(t, d);
                  const pendiente = revision === "pendiente";
                  return (
                    <div key={d} className="contents">
                      <dt className="text-muted">{ETIQUETAS[d]}</dt>
                      <dd className="min-w-0 truncate text-paper">
                        {valorAMostrar(d, valor)}
                        <span className="ml-2 text-muted">
                          {formatearConfianza(confianza)}
                          {pendiente ? " · por revisar" : ""}
                        </span>
                      </dd>
                    </div>
                  );
                })}
              </dl>
            </div>

            <div className="flex shrink-0 items-center gap-2">
              <Button
                variant="ghost"
                disabled={confirmarMutation.isPending}
                onClick={() => setPorConfirmar(t)}
              >
                Confirmar
              </Button>
              <Button
                variant="ghost"
                disabled={confirmarMutation.isPending}
                onClick={() => navigate(`/revision/${t.id}/corregir`)}
              >
                Corregir
              </Button>
            </div>

            {errorId === t.id && error && <span className="text-xs text-danger">{error}</span>}
          </div>
        ))}
        {tickets.length === 0 && !isLoading && (
          <p className="px-4 py-6 text-center text-sm text-muted">No hay predicciones pendientes.</p>
        )}
      </div>

      {porConfirmar && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          onClick={() => !confirmarMutation.isPending && setPorConfirmar(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="confirmar-titulo"
            className="w-full max-w-lg border border-line bg-panel p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 id="confirmar-titulo" className="text-base font-semibold">
              Confirmar clasificación
            </h3>
            <p className="mt-1 font-mono text-sm text-paper">{porConfirmar.code ?? porConfirmar.id}</p>
             <p className="mt-0.5 text-xs text-muted">
              {porConfirmar.incident_title || "(sin título)"}
            </p>

            <div className="mt-3 border border-line p-3">
              <p className="text-xs uppercase text-muted">Descripción</p>
              <p className="mt-1.5 max-h-32 overflow-y-auto whitespace-pre-wrap break-words text-sm text-paper">
                {porConfirmar.description?.trim() || "(sin descripción)"}
              </p>
            </div>

            <p className="mt-4 text-sm text-muted">
              Se aceptarán las predicciones del modelo y se aplicarán en Proactivanet:
            </p>

            <dl className="mt-3 divide-y divide-line border border-line text-sm">
              {DIMENSIONES.map((d) => {
                const { valor, confianza, revision } = datosDimension(porConfirmar, d);
                return (
                  <div key={d} className="grid grid-cols-[7rem_1fr] gap-3 px-3 py-2">
                    <dt className="text-muted">{ETIQUETAS[d]}</dt>
                    <dd className="min-w-0 text-paper">
                      <span className="break-words">{valorAMostrar(d, valor)}</span>
                      <span className="mt-0.5 block text-xs text-muted">
                        Confianza {formatearConfianza(confianza)} · {textoRevision(revision)}
                      </span>
                    </dd>
                  </div>
                );
              })}
            </dl>

            <p className="mt-3 text-xs text-muted">
              Se registrará como "confirmado" solo lo que está pendiente de revisión. La automatización
              guardará los tres valores en el ticket y puede tardar cerca de un minuto.
            </p>

            <div className="mt-5 flex justify-end gap-2">
              <Button
                variant="ghost"
                disabled={confirmarMutation.isPending}
                onClick={() => setPorConfirmar(null)}
              >
                Cancelar
              </Button>
              <Button
                disabled={confirmarMutation.isPending}
                onClick={() => confirmarMutation.mutate(porConfirmar.id)}
              >
                {confirmarMutation.isPending ? "Confirmando…" : "Aceptar"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}