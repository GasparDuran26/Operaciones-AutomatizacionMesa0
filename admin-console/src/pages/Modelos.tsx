import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { Button } from "../components/ui/Button";

interface Modelo {
  id: number;
  nombre: string;
  version: string;
  archivo: string;
  accuracy: number | null;
  f1_score: number | null;
  fecha_entrenamiento: string;
  activo: boolean;
  tipo: "padtypes" | "categoria" | "subcategoria";
}

interface TrainingJob {
  id: string;
  estado: "en_progreso" | "completado" | "error";
  returncode: number | null;
  stderr?: string;
}

type Tipo = Modelo["tipo"];
type Grupo = "padtypes" | "categoria_subcategoria";

const ETIQUETA_TIPO: Record<Tipo, string> = {
  padtypes: "Tipo",
  categoria: "Categoría",
  subcategoria: "Subcategoría",
};

function formatearMetrica(valor: number | null) {
  return valor != null ? `${(valor * 100).toFixed(2)}%` : "—";
}

function esperar(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function esperarJob(jobId: string, token: string | null): Promise<TrainingJob> {
  let job: TrainingJob;
  do {
    await esperar(3000);
    job = await api.get<TrainingJob>(`/modelos/reentrenamientos/${jobId}`, token);
  } while (job.estado === "en_progreso");
  return job;
}

export default function Modelos() {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  const [estadoPorGrupo, setEstadoPorGrupo] = useState<Record<Grupo, string | null>>({
    padtypes: null,
    categoria_subcategoria: null,
  });
  const [mensajePorGrupo, setMensajePorGrupo] = useState<Record<Grupo, string | null>>({
    padtypes: null,
    categoria_subcategoria: null,
  });
  const [activandoArchivo, setActivandoArchivo] = useState<string | null>(null);

  const { data, isLoading, isError } = useQuery({
    queryKey: ["modelos"],
    queryFn: () => api.get<{ total: number; modelos: Modelo[] }>("/modelos", token),
  });

  function setEstado(grupo: Grupo, estado: string | null) {
    setEstadoPorGrupo((prev) => ({ ...prev, [grupo]: estado }));
  }
  function setMensaje(grupo: Grupo, mensaje: string | null) {
    setMensajePorGrupo((prev) => ({ ...prev, [grupo]: mensaje }));
  }

  async function entrenarPadtypes() {
    if (!confirm("Reentrenar el modelo de Tipo. Este proceso puede tardar varios minutos y la página quedará ocupada mientras tanto. ¿Continuar?")) {
      return;
    }
    setMensaje("padtypes", null);

    try {
      setEstado("padtypes", "Construyendo dataset…");
      const dataset = await api.post<{ dataset_built: boolean }>(`/modelos/dataset/padtypes`, {}, token);

      if (!dataset.dataset_built) {
        setEstado("padtypes", null);
        setMensaje("padtypes", "No hay suficiente feedback nuevo para generar el dataset. Reentrenamiento cancelado.");
        return;
      }

      setEstado("padtypes", "Entrenando…");
      await api.post(`/modelos/reentrenamientos/padtypes`, {}, token);

      setEstado("padtypes", "Evaluando…");
      const evaluacion = await api.post<{ metrics: { promovido: boolean } }>(
        `/modelos/evaluaciones/padtypes`, {}, token
      );

      setEstado("padtypes", null);
      setMensaje(
        "padtypes",
        evaluacion.metrics.promovido
          ? "Entrenamiento completado: el nuevo modelo fue promovido a activo."
          : "Entrenamiento completado: el nuevo modelo no superó al actual, sigue vigente el anterior."
      );
      queryClient.invalidateQueries({ queryKey: ["modelos"] });
    } catch (err) {
      setEstado("padtypes", null);
      setMensaje("padtypes", err instanceof ApiError ? err.message : "Ocurrió un error durante el proceso.");
    }
  }

  async function entrenarCategoriaYSubcategoria() {
    if (!confirm("Reentrenar los modelos de Categoría y Subcategoría. Este proceso entrena ambos en conjunto y puede tardar varios minutos. La página quedará ocupada mientras tanto. ¿Continuar?")) {
      return;
    }
    const grupo: Grupo = "categoria_subcategoria";
    setMensaje(grupo, null);

    try {
      // dataset único, sirve para ambos modelos
      setEstado(grupo, "Construyendo dataset…");
      const dataset = await api.post<{ dataset_built: boolean }>(`/modelos/dataset/categoria`, {}, token);

      if (!dataset.dataset_built) {
        setEstado(grupo, null);
        setMensaje(grupo, "No hay suficiente feedback nuevo para generar el dataset. Reentrenamiento cancelado.");
        return;
      }

      // --- categoría ---
      setEstado(grupo, "Entrenando categoría…");
      const { job_id: jobCategoria } = await api.post<{ job_id: string }>(
        `/modelos/reentrenamientos/categoria`, {}, token
      );
      const jobCat = await esperarJob(jobCategoria, token);
      if (jobCat.estado === "error") {
        setEstado(grupo, null);
        setMensaje(grupo, `El entrenamiento de categoría falló: ${jobCat.stderr ?? "sin detalle"}`);
        return;
      }

      setEstado(grupo, "Evaluando categoría…");
      const evalCategoria = await api.post<{ metrics: { promovido: boolean } }>(
        `/modelos/evaluaciones/categoria`, {}, token
      );

      // --- subcategoría ---
      setEstado(grupo, "Entrenando subcategoría…");
      const { job_id: jobSubcategoria } = await api.post<{ job_id: string }>(
        `/modelos/reentrenamientos/subcategoria`, {}, token
      );
      const jobSub = await esperarJob(jobSubcategoria, token);
      if (jobSub.estado === "error") {
        setEstado(grupo, null);
        setMensaje(
          grupo,
          `Categoría: ${evalCategoria.metrics.promovido ? "promovida" : "no promovida"}. ` +
          `El entrenamiento de subcategoría falló: ${jobSub.stderr ?? "sin detalle"}`
        );
        queryClient.invalidateQueries({ queryKey: ["modelos"] });
        return;
      }

      setEstado(grupo, "Evaluando subcategoría…");
      const evalSubcategoria = await api.post<{ metrics: { promovido: boolean } }>(
        `/modelos/evaluaciones/subcategoria`, {}, token
      );

      setEstado(grupo, null);
      setMensaje(
        grupo,
        `Entrenamiento completado. Categoría: ${evalCategoria.metrics.promovido ? "promovida a activa" : "no superó al modelo actual"}. ` +
        `Subcategoría: ${evalSubcategoria.metrics.promovido ? "promovida a activa" : "no superó al modelo actual"}.`
      );
      queryClient.invalidateQueries({ queryKey: ["modelos"] });
    } catch (err) {
      setEstado(grupo, null);
      setMensaje(grupo, err instanceof ApiError ? err.message : "Ocurrió un error durante el proceso.");
    }
  }

  async function activarModelo(tipo: Tipo, archivo: string) {
    if (!confirm(`¿Activar este modelo de ${ETIQUETA_TIPO[tipo]} manualmente? Reemplazará al modelo activo actual.`)) {
      return;
    }
    setActivandoArchivo(archivo);
    try {
      await api.post(`/modelos/models/activar`, { tipo, archivo }, token);
      queryClient.invalidateQueries({ queryKey: ["modelos"] });
    } catch (err) {
      const grupo: Grupo = tipo === "padtypes" ? "padtypes" : "categoria_subcategoria";
      setMensaje(grupo, err instanceof ApiError ? err.message : "No se pudo activar el modelo.");
    } finally {
      setActivandoArchivo(null);
    }
  }

  const modelos = data?.modelos ?? [];
  const grupos: Record<string, Modelo[]> = {};
  for (const m of modelos) {
    (grupos[m.tipo] ??= []).push(m);
  }

  function TablaModelo({ tipo }: { tipo: Tipo }) {
    const lista = grupos[tipo] ?? [];
    return (
      <div className="mt-3 overflow-hidden border border-line bg-panel">
        <table className="w-full text-left text-sm">
          <thead>
            <tr className="border-b border-line text-xs uppercase text-muted">
              <th className="px-4 py-2 font-normal">{ETIQUETA_TIPO[tipo]}</th>
              <th className="px-4 py-2 font-normal">Archivo</th>
              <th className="px-4 py-2 font-normal">Accuracy</th>
              <th className="px-4 py-2 font-normal">F1</th>
              <th className="px-4 py-2 font-normal">Entrenado</th>
              <th className="px-4 py-2 font-normal">Estado</th>
              <th className="px-4 py-2 font-normal"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {lista.map((m) => (
              <tr key={m.id}>
                <td className="px-4 py-2 font-mono text-paper">{m.version}</td>
                <td className="max-w-xs truncate px-4 py-2 font-mono text-xs text-muted">{m.archivo}</td>
                <td className="px-4 py-2 text-paper">{formatearMetrica(m.accuracy)}</td>
                <td className="px-4 py-2 text-paper">{formatearMetrica(m.f1_score)}</td>
                <td className="px-4 py-2 text-muted">{new Date(m.fecha_entrenamiento).toLocaleString()}</td>
                <td className="px-4 py-2">
                  {m.activo ? <span className="text-xs text-signal">Activo</span> : <span className="text-xs text-muted">—</span>}
                </td>
                <td className="px-4 py-2 text-right">
                  {!m.activo && (
                    <Button
                      variant="ghost"
                      disabled={activandoArchivo === m.archivo}
                      onClick={() => activarModelo(tipo, m.archivo)}
                    >
                      {activandoArchivo === m.archivo ? "Activando…" : "Activar"}
                    </Button>
                  )}
                </td>
              </tr>
            ))}
            {lista.length === 0 && (
              <tr>
                <td colSpan={7} className="px-4 py-6 text-center text-sm text-muted">
                  Sin modelos entrenados todavía.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <div>
      <h2 className="text-lg font-semibold">Modelos</h2>
      <p className="mt-1 text-sm text-muted">
        Historial de entrenamientos y modelo activo por tipo.
      </p>

      {isLoading && <p className="mt-6 text-sm text-muted">Cargando…</p>}
      {isError && <p className="mt-6 text-sm text-danger">No se pudo cargar el listado de modelos.</p>}

      {data && (
        <>
          <div className="mt-8">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-paper">Tipo</h3>
              <div className="flex items-center gap-3">
                {estadoPorGrupo.padtypes && (
                  <span className="text-xs text-muted">{estadoPorGrupo.padtypes}</span>
                )}
                <Button variant="ghost" disabled={!!estadoPorGrupo.padtypes} onClick={entrenarPadtypes}>
                  Reentrenar
                </Button>
              </div>
            </div>
            {mensajePorGrupo.padtypes && <p className="mt-1 text-xs text-muted">{mensajePorGrupo.padtypes}</p>}
            <TablaModelo tipo="padtypes" />
          </div>

          <div className="mt-8">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-paper">Categoría y Subcategoría</h3>
              <div className="flex items-center gap-3">
                {estadoPorGrupo.categoria_subcategoria && (
                  <span className="text-xs text-muted">{estadoPorGrupo.categoria_subcategoria}</span>
                )}
                <Button
                  variant="ghost"
                  disabled={!!estadoPorGrupo.categoria_subcategoria}
                  onClick={entrenarCategoriaYSubcategoria}
                >
                  Reentrenar ambos
                </Button>
              </div>
            </div>
            {mensajePorGrupo.categoria_subcategoria && (
              <p className="mt-1 text-xs text-muted">{mensajePorGrupo.categoria_subcategoria}</p>
            )}
            <p className="mt-3 text-xs uppercase text-muted">Categoría</p>
            <TablaModelo tipo="categoria" />
            <p className="mt-4 text-xs uppercase text-muted">Subcategoría</p>
            <TablaModelo tipo="subcategoria" />
          </div>
        </>
      )}
    </div>
  );
}