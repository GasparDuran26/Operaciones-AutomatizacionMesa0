import { useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { useQuery, useMutation } from "@tanstack/react-query";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { Button } from "../components/ui/Button";

interface PrediccionDetalle {
  id: string;
  code: string | null;
  incident_title: string | null;
  description: string | null;
  cliente_nombre: string | null;
  tipo_predicho: string | null;
  categoria_predicha: string | null;
  subcategoria_predicha: string | null;
  grupo_predicho: string | null;
}

interface Opcion {
  nombre: string;
  id: string;
}

interface ResultadoCorreccion {
  status: string;
  campos_actualizados: string[];
  proactivanet: { status: string; message: string };
}

const OPCIONES_TIPO: Opcion[] = [
  { nombre: "Incidente", id: "D937532B-6762-4521-9F60-254D2D2D8B2E" },
  { nombre: "Requerimiento", id: "C87AF0DB-319C-432A-8850-29F46FC36402" },
];

// Sin subcategoría.
const SIN_SUBCATEGORIA: Opcion = { nombre: "/", id: "" };

export default function RevisionCorregir() {
  const { id } = useParams<{ id: string }>();
  const { token } = useAuth();
  const navigate = useNavigate();

  const [tipoSel, setTipoSel] = useState<Opcion | null>(null);
  const [categoriaSel, setCategoriaSel] = useState<Opcion | null>(null);
  const [subcategoriaSel, setSubcategoriaSel] = useState<Opcion | null>(null);
  const [grupoSel, setGrupoSel] = useState<Opcion | null>(null);
  const [resultado, setResultado] = useState<ResultadoCorreccion | null>(null);
  const [error, setError] = useState<string | null>(null);

  const { data: pred, isLoading } = useQuery({
    queryKey: ["prediccion", id],
    queryFn: () => api.get<PrediccionDetalle>(`/predicciones/${id}`, token),
    enabled: !!id,
  });

  const { data: opcionesCategoria } = useQuery({
    queryKey: ["opciones-categoria", id],
    queryFn: () =>
      api.get<{ cliente: string | null; opciones: Opcion[] }>(
        `/predicciones/${id}/opciones-categoria`,
        token
      ),
    enabled: !!id,
  });

  const { data: opcionesSubcategoria } = useQuery({
    queryKey: ["opciones-subcategoria", id, categoriaSel?.nombre],
    queryFn: () =>
      api.get<{ opciones: Opcion[] }>(
        `/predicciones/${id}/opciones-subcategoria?categoria=${encodeURIComponent(categoriaSel!.nombre)}`,
        token
      ),
    enabled: !!id && !!categoriaSel,
  });
  
  const { data: opcionesGrupo } = useQuery({
    queryKey: ["opciones-grupo", id],
    queryFn: () =>
      api.get<{ opciones: Opcion[] }>(`/predicciones/${id}/opciones-grupo`, token),
    enabled: !!id,
  });

  const corregirMutation = useMutation({
    mutationFn: () =>
      api.post<ResultadoCorreccion>(
        `/predicciones/${id}/corregir`,
        {
          ...(tipoSel ? { tipo_nombre: tipoSel.nombre, tipo_id: tipoSel.id } : {}),
          ...(categoriaSel ? { categoria_nombre: categoriaSel.nombre, categoria_id: categoriaSel.id } : {}),
          ...(subcategoriaSel ? { subcategoria_nombre: subcategoriaSel.nombre, subcategoria_id: subcategoriaSel.id } : {}),
          ...(grupoSel ? { grupo_nombre: grupoSel.nombre, grupo_id: grupoSel.id } : {}),
        },
        token
      ),
    onSuccess: (data) => {
      setError(null);
      setResultado(data);
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "No se pudo guardar la corrección."),
  });

  if (isLoading || !pred) {
    return <p className="text-sm text-muted">Cargando ticket…</p>;
  }

  const huboExito = resultado?.proactivanet.status === "success";

  // SIN_SUBCATEGORIA
  const subOpciones = (opcionesSubcategoria?.opciones ?? []).filter((o) => o.nombre !== "/");

  return (
    <div className="max-w-xl"> 
      <button onClick={() => navigate("/revision")} className="text-sm text-muted hover:text-paper">
        ← Volver a la cola
      </button>

            <h2 className="mt-3 text-lg font-semibold">Corregir ticket</h2>
      <p className="mt-1 font-mono text-sm text-paper">{pred.code ?? pred.id}</p>
      <p className="mt-1 text-sm text-muted">{pred.incident_title || "(sin título)"}</p>
      <p className="mt-0.5 text-sm text-muted">{pred.cliente_nombre ?? "cliente desconocido"}</p>

      <div className="mt-4 border border-line bg-panel p-4">
        <p className="text-xs uppercase text-muted">Descripción</p>
        <p className="mt-2 max-h-48 overflow-y-auto whitespace-pre-wrap break-words text-sm text-paper">
          {pred.description?.trim() || "(sin descripción)"}
        </p>
      </div>

      <div className="mt-6 space-y-4 border border-line bg-panel p-5">
        <div>
          <label className="text-xs uppercase text-muted">
            Tipo <span className="normal-case text-muted">(actual: {pred.tipo_predicho ?? "—"})</span>
          </label>
          <select
            className="mt-1 w-full border border-line bg-panel px-3 py-2 font-mono text-sm text-paper"
            value={tipoSel?.nombre ?? ""}
            onChange={(e) => {
              const opcion = OPCIONES_TIPO.find((o) => o.nombre === e.target.value) ?? null;
              setTipoSel(opcion);
            }}
          >
            <option value="">Sin cambio</option>
            {OPCIONES_TIPO.map((o) => (
              <option key={o.id} value={o.nombre}>{o.nombre}</option>
            ))}
          </select>
        </div>

        <div>
          <label className="text-xs uppercase text-muted">
            Categoría <span className="normal-case text-muted">(actual: {pred.categoria_predicha ?? "—"})</span>
          </label>
          <select
            className="mt-1 w-full border border-line bg-panel px-3 py-2 font-mono text-sm text-paper"
            value={categoriaSel?.nombre ?? ""}
            onChange={(e) => {
              const opcion = opcionesCategoria?.opciones.find((o) => o.nombre === e.target.value) ?? null;
              setCategoriaSel(opcion);
              setSubcategoriaSel(opcion ? SIN_SUBCATEGORIA : null);
            }}
          >
            <option value="">Sin cambio</option>
            {opcionesCategoria?.opciones.map((o) => (
              <option key={o.id} value={o.nombre}>{o.nombre}</option>
            ))}
          </select>
        </div>

        <div>
          <label className="text-xs uppercase text-muted">
            Subcategoría <span className="normal-case text-muted">(actual: {pred.subcategoria_predicha ?? "—"})</span>
          </label>
          <select
            className="mt-1 w-full border border-line bg-panel px-3 py-2 font-mono text-sm text-paper disabled:opacity-50"
            value={subcategoriaSel?.nombre ?? ""}
            disabled={!categoriaSel}
            onChange={(e) => {
              if (e.target.value === "/") {
                setSubcategoriaSel(SIN_SUBCATEGORIA);
                return;
              }
              setSubcategoriaSel(subOpciones.find((o) => o.nombre === e.target.value) ?? null);
            }}
          >
            {!categoriaSel ? (
              <option value="">Sin cambio</option>
            ) : (
              <>
                <option value="/">/</option>
                {subOpciones.map((o) => (
                  <option key={o.id} value={o.nombre}>
                    {o.nombre}
                  </option>
                ))}
              </>
            )}
          </select>
        </div>

        <div>
          <label className="text-xs uppercase text-muted">
            Grupo <span className="normal-case text-muted">(actual: {pred.grupo_predicho ?? "—"})</span>
          </label>
          <select
            className="mt-1 w-full border border-line bg-panel px-3 py-2 font-mono text-sm text-paper"
            value={grupoSel?.nombre ?? ""}
            onChange={(e) => {
              const opcion = opcionesGrupo?.opciones.find((o) => o.nombre === e.target.value) ?? null;
              setGrupoSel(opcion);
            }}
          >
            <option value="">Sin cambio</option>
            {opcionesGrupo?.opciones.map((o) => (
              <option key={o.id} value={o.nombre}>{o.nombre}</option>
            ))}
          </select>
        </div>

        {error && <p className="text-sm text-danger">{error}</p>}

        {resultado && (
          <p className={`text-sm ${huboExito ? "text-paper" : "text-danger"}`}>
            {huboExito
              ? "Corrección guardada y aplicada en Proactivanet."
              : `Corrección guardada en base de datos, pero falló la actualización en Proactivanet: ${resultado.proactivanet.message}`}
          </p>
        )}

        <div className="flex gap-2">
          <Button
            disabled={(!tipoSel && !categoriaSel && !subcategoriaSel && !grupoSel) || corregirMutation.isPending}
            onClick={() => corregirMutation.mutate()}
          >
            {corregirMutation.isPending ? "Guardando…" : "Guardar y aplicar"}
          </Button>
          {resultado && (
            <Button variant="ghost" onClick={() => navigate("/revision")}>
              Volver a la cola
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}