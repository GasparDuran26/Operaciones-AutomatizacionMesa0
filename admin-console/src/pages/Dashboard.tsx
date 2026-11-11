import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useState } from "react";
import { useAuth } from "../lib/auth";
import { api } from "../lib/api";

// ---------- Tipos (espejo de lo que devuelve metricas.py) ----------

const CAMPOS = ["tipo", "categoria", "subcategoria"] as const;
type Campo = (typeof CAMPOS)[number];

const ETIQUETA: Record<Campo, string> = {
  tipo: "Tipo",
  categoria: "Categoría",
  subcategoria: "Subcategoría",
};

interface ResumenDim {
  total: number | null;
  pendientes: number | null;
  auto_aceptados: number | null;
}
type Resumen = Record<Campo, ResumenDim> & { tickets: ResumenDim };

interface Confianza {
  promedio: number | null;
  minimo: number | null;
  maximo: number | null;
  bajo_threshold: number | null;
}

interface Accuracy {
  accuracy: number | null;
  total_revisados: number | null;
}

interface VolumenPunto {
  dia: string;
  total: number;
}

interface DistribucionItem {
  valor: string;
  total: number;
}

interface VersionModelo {
  version: string;
  accuracy: number | null;
  f1_score: number | null;
  fecha_entrenamiento: string;
  activo: boolean;
}

// ---------- Helpers de formato ----------

const num = (n: number | null | undefined) => (n ?? 0).toLocaleString("es-MX");

const pct = (parte: number | null | undefined, todo: number | null | undefined) =>
  todo ? `${Math.round(((parte ?? 0) / todo) * 100)}%` : "—";

// Acepta tanto 0–1 como 0–100, por si models.accuracy se guardó de cualquiera de las dos formas.
const metrica = (v: number | null | undefined) => {
  if (v == null) return "—";
  const p = v <= 1 ? v * 100 : v;
  return `${p.toFixed(1)}%`;
};

const fecha = (iso: string) =>
  new Date(iso).toLocaleDateString("es-MX", { day: "2-digit", month: "short", year: "numeric" });

// ---------- Componente principal ----------

export default function ResumenPantalla() {
  const { token } = useAuth();

  const { data, isLoading, isError } = useQuery({
    queryKey: ["metricas-resumen"],
    queryFn: () => api.get<Resumen>("/metricas/resumen", token),
  });

  // Un ticket pendiente lo es en las tres dimensiones pero se debe saber en cuales de ellas es pendiente
  const pendientes = data?.tickets.pendientes ?? 0;

  return (
    <div className="space-y-10">
      <header>
        <h2 className="text-lg font-semibold">Resumen</h2>
        <p className="mt-1 text-sm text-muted">Estado de las predicciones y de los modelos.</p>
      </header>

      {isLoading && <p className="text-sm text-muted">Cargando…</p>}
      {isError && <p className="text-sm text-danger">No se pudo cargar el resumen.</p>}

      {data && (
        <>
          {/* Lo más accionable va primero: lo que espera una decisión humana */}
          <section className="flex flex-wrap items-end justify-between gap-4 border border-line bg-panel px-5 py-5">
            <div>
              <p className="font-mono text-4xl text-paper">{num(pendientes)}</p>
              <p className="mt-1 text-sm text-muted">
                {pendientes === 1
                  ? "predicción espera revisión"
                  : "predicciones esperan revisión"}
                {" · "}
                {pct(data.tickets.auto_aceptados, data.tickets.total)} se aceptó sin revisión
              </p>
            </div>
            <Link
              to="/revision"
              className="border border-line px-3 py-1.5 text-sm text-paper hover:bg-line/40"
            >
              Revisar pendientes
            </Link>
          </section>

          <section>
            <h3 className="text-sm font-semibold">Por dimensión</h3>
            <div className="mt-3 overflow-x-auto border border-line bg-panel">
              <table className="w-full min-w-[640px] text-sm">
                <thead className="border-b border-line text-left text-xs text-muted">
                  <tr>
                    <th className="px-4 py-2 font-normal">Dimensión</th>
                    <th className="px-4 py-2 text-right font-normal">Predicciones</th>
                    <th className="px-4 py-2 text-right font-normal">Pendientes</th>
                    <th className="px-4 py-2 text-right font-normal">Sin revisión</th>
                    <th className="px-4 py-2 text-right font-normal">Confianza media</th>
                    <th className="px-4 py-2 text-right font-normal">Bajo el umbral</th>
                    <th className="px-4 py-2 text-right font-normal">Acierto en revisados</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {CAMPOS.map((campo) => (
                    <FilaDimension key={campo} campo={campo} resumen={data[campo]} />
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-muted">
              El acierto se calcula solo con predicciones que un humano ya revisó. Como se revisan
              las de baja confianza, no representa el acierto global del modelo.
            </p>
          </section>

          <div className="grid gap-10 lg:grid-cols-2">
            <Volumen />
            <Distribucion />
          </div>

          <ModelosActivos />
        </>
      )}
    </div>
  );
}

// ---------- Fila de la tabla (cada una pide su confianza y su acierto) ----------

function FilaDimension({ campo, resumen }: { campo: Campo; resumen: ResumenDim }) {
  const { token } = useAuth();

  const confianza = useQuery({
    queryKey: ["metricas-confianza", campo],
    queryFn: () => api.get<Confianza>(`/metricas/confianza/${campo}`, token),
  });
  const accuracy = useQuery({
    queryKey: ["metricas-accuracy", campo],
    queryFn: () => api.get<Accuracy>(`/metricas/accuracy/${campo}`, token),
  });

  const conf = confianza.data?.promedio;

  return (
    <tr>
      <td className="px-4 py-2.5 text-paper">{ETIQUETA[campo]}</td>
      <td className="px-4 py-2.5 text-right font-mono">{num(resumen.total)}</td>
      <td className="px-4 py-2.5 text-right font-mono">{num(resumen.pendientes)}</td>
      <td className="px-4 py-2.5 text-right font-mono">
        {num(resumen.auto_aceptados)}{" "}
        <span className="text-xs text-muted">({pct(resumen.auto_aceptados, resumen.total)})</span>
      </td>
      <td className="px-4 py-2.5 text-right font-mono">
        {confianza.isLoading ? "…" : conf == null ? "—" : `${(conf * 100).toFixed(1)}%`}
      </td>
      <td className="px-4 py-2.5 text-right font-mono">
        {confianza.isLoading ? "…" : num(confianza.data?.bajo_threshold)}
      </td>
      <td className="px-4 py-2.5 text-right font-mono">
        {accuracy.isLoading ? (
          "…"
        ) : (
          <>
            {metrica(accuracy.data?.accuracy)}{" "}
            <span className="text-xs text-muted">de {num(accuracy.data?.total_revisados)}</span>
          </>
        )}
      </td>
    </tr>
  );
}

// ---------- Volumen por día ----------

const PERIODOS = [7, 30, 90] as const;

function Volumen() {
  const { token } = useAuth();
  const [dias, setDias] = useState<(typeof PERIODOS)[number]>(30);

  const { data, isLoading, isError } = useQuery({
    queryKey: ["metricas-volumen", dias],
    queryFn: () => api.get<VolumenPunto[]>(`/metricas/volumen?dias=${dias}`, token),
  });

  const puntos = data ?? [];
  const max = Math.max(1, ...puntos.map((p) => p.total));
  const total = puntos.reduce((acc, p) => acc + p.total, 0);

  return (
    <section>
      <div className="flex items-baseline justify-between">
        <h3 className="text-sm font-semibold">Predicciones por día</h3>
        <div className="flex gap-1">
          {PERIODOS.map((d) => (
            <button
              key={d}
              type="button"
              onClick={() => setDias(d)}
              aria-pressed={dias === d}
              className={`px-2 py-0.5 text-xs ${
                dias === d ? "border border-line text-paper" : "text-muted hover:text-paper"
              }`}
            >
              {d} días
            </button>
          ))}
        </div>
      </div>

      <div className="mt-3 border border-line bg-panel p-4">
        {isLoading && <p className="text-sm text-muted">Cargando…</p>}
        {isError && <p className="text-sm text-danger">No se pudo cargar el volumen.</p>}
        {!isLoading && !isError && puntos.length === 0 && (
          <p className="text-sm text-muted">No hay predicciones en este periodo.</p>
        )}
        {puntos.length > 0 && (
          <>
            <div className="flex h-32 items-end gap-px" role="img" aria-label="Predicciones por día">
              {puntos.map((p) => (
                <div
                  key={p.dia}
                  title={`${fecha(p.dia)}: ${p.total}`}
                  className="flex-1 bg-paper/80"
                  style={{ height: `${(p.total / max) * 100}%`, minHeight: 2 }}
                />
              ))}
            </div>
            <div className="mt-2 flex justify-between text-xs text-muted">
              <span>{fecha(puntos[0].dia)}</span>
              <span>{num(total)} en total</span>
              <span>{fecha(puntos[puntos.length - 1].dia)}</span>
            </div>
          </>
        )}
      </div>
    </section>
  );
}

// ---------- Distribución de lo predicho ----------

function Distribucion() {
  const { token } = useAuth();
  const [campo, setCampo] = useState<Campo>("categoria");

  const { data, isLoading, isError } = useQuery({
    queryKey: ["metricas-distribucion", campo],
    queryFn: () => api.get<DistribucionItem[]>(`/metricas/distribucion/${campo}?top=8`, token),
  });

  const items = data ?? [];
  const max = Math.max(1, ...items.map((i) => i.total));

  return (
    <section>
      <div className="flex items-baseline justify-between">
        <h3 className="text-sm font-semibold">Lo más predicho</h3>
        <div className="flex gap-1">
          {CAMPOS.map((c) => (
            <button
              key={c}
              type="button"
              onClick={() => setCampo(c)}
              aria-pressed={campo === c}
              className={`px-2 py-0.5 text-xs ${
                campo === c ? "border border-line text-paper" : "text-muted hover:text-paper"
              }`}
            >
              {ETIQUETA[c]}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-3 space-y-2 border border-line bg-panel p-4">
        {isLoading && <p className="text-sm text-muted">Cargando…</p>}
        {isError && <p className="text-sm text-danger">No se pudo cargar la distribución.</p>}
        {!isLoading && !isError && items.length === 0 && (
          <p className="text-sm text-muted">Todavía no hay predicciones de esta dimensión.</p>
        )}
        {items.map((i) => (
          <div key={i.valor}>
            <div className="flex justify-between gap-3 text-xs">
              <span className="truncate text-paper" title={i.valor}>
                {i.valor}
              </span>
              <span className="font-mono text-muted">{num(i.total)}</span>
            </div>
            <div className="mt-1 h-1.5 bg-line">
              <div className="h-full bg-paper/80" style={{ width: `${(i.total / max) * 100}%` }} />
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

// ---------- Modelo activo por dimensión ----------

// Ajusta esta lista a los valores reales de TipoModelo en api-admin.
const MODELOS = [
  { id: "padtypes", etiqueta: "Tipo" },
  { id: "categoria", etiqueta: "Categoría" },
  { id: "subcategoria", etiqueta: "Subcategoría" },
] as const;

function ModelosActivos() {
  return (
    <section>
      <h3 className="text-sm font-semibold">Modelos en uso</h3>
      <div className="mt-3 overflow-x-auto border border-line bg-panel">
        <table className="w-full min-w-[520px] text-sm">
          <thead className="border-b border-line text-left text-xs text-muted">
            <tr>
              <th className="px-4 py-2 font-normal">Modelo</th>
              <th className="px-4 py-2 font-normal">Versión</th>
              <th className="px-4 py-2 text-right font-normal">Exactitud</th>
              <th className="px-4 py-2 text-right font-normal">F1</th>
              <th className="px-4 py-2 text-right font-normal">Entrenado</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {MODELOS.map((m) => (
            <FilaModelo key={m.id} id={m.id} etiqueta={m.etiqueta} />
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function FilaModelo({ id, etiqueta }: { id: string; etiqueta: string }) {
  const { token } = useAuth();

  const { data, isLoading, isError } = useQuery({
    queryKey: ["metricas-modelo", id],
    queryFn: () => api.get<VersionModelo[]>(`/metricas/modelos/${id}/evolucion`, token),
    retry: false,
  });

  // El endpoint devuelve el historial ordenado por fecha: tomamos el activo,
  // o la versión más reciente si ninguno está marcado.
  const versiones = data ?? [];
  const actual = versiones.find((v) => v.activo) ?? versiones[versiones.length - 1];
  
  return (
    <tr>
      <td className="px-4 py-2.5 text-paper">{etiqueta}</td>
      {isLoading ? (
        <td colSpan={4} className="px-4 py-2.5 text-muted">
          …
        </td>
      ) : isError || !actual ? (
        <td colSpan={4} className="px-4 py-2.5 text-muted">
          {isError ? "No se pudo cargar" : "Sin modelo entrenado"}
        </td>
      ) : (
        <>
          <td className="px-4 py-2.5 font-mono">{actual.version}</td>
          <td className="px-4 py-2.5 text-right font-mono">{metrica(actual.accuracy)}</td>
          <td className="px-4 py-2.5 text-right font-mono">{metrica(actual.f1_score)}</td>
          <td className="px-4 py-2.5 text-right text-muted">{fecha(actual.fecha_entrenamiento)}</td>
        </>
      )}
    </tr>
  );
}