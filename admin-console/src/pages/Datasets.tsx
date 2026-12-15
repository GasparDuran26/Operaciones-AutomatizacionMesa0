import { useRef, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../lib/auth";
import { api } from "../lib/api";
import { Button } from "../components/ui/Button";
import {
  descargarDataset,
  eliminarDataset,
  reemplazarDataset,
  type DatasetInfo,
  type PreviewDataset,
  type ResultadoReemplazo,
} from "../lib/datasets";

const LIMITE = 50;

const NOMBRES: Record<string, { titulo: string; detalle: string }> = {
  "categorias-activas": {
    titulo: "Categorías activas",
    detalle: "Relaciona el nombre de cada categoría con su ID en Proactivanet.",
  },
  clientes: {
    titulo: "Clientes",
    detalle: "Catálogo de clientes (ID y nombre) que usan los modelos de categoría y subcategoría.",
  },
  "clientes-categorias": {
    titulo: "Clientes y categorías",
    detalle: "Categorías disponibles para cada cliente, en formato ancho (una columna por categoría).",
  },
  "grupos-activos": {
    titulo: "Grupos activos",
    detalle: "Relaciona el nombre de cada grupo con su ID en Proactivanet.",
  }
};

const APLICACION = {
  inmediata: "Se aplica en cuanto se reemplaza.",
  reentrenamiento: "Surte efecto al reentrenar los modelos de categoría y subcategoría.",
};

const num = (n: number | null | undefined) => (n ?? 0).toLocaleString("es-MX");

const kb = (b?: number) => (b == null ? "—" : `${(b / 1024).toLocaleString("es-MX", { maximumFractionDigits: 1 })} KB`);

const fechaHora = (iso?: string) =>
  iso
    ? new Date(iso).toLocaleString("es-MX", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" })
    : "—";

const mensaje = (e: unknown, defecto: string) => (e instanceof Error ? e.message : defecto);

export default function Datasets() {
  const { token, usuario } = useAuth();
  const esAdmin = usuario?.role === "admin";

  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const destinoRef = useRef<string | null>(null);

  const [seleccionado, setSeleccionado] = useState<string | null>(null);
  const [pagina, setPagina] = useState(0);
  const [confirmando, setConfirmando] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [resultado, setResultado] = useState<ResultadoReemplazo | null>(null);

  const lista = useQuery({
    queryKey: ["datasets", "lista"],
    queryFn: () => api.get<{ datasets: DatasetInfo[] }>("/datasets", token),
  });

  const preview = useQuery({
    queryKey: ["datasets", "preview", seleccionado, pagina],
    queryFn: () =>
      api.get<PreviewDataset>(
        `/datasets/${seleccionado}/preview?limit=${LIMITE}&offset=${pagina * LIMITE}`,
        token,
      ),
    enabled: !!seleccionado,
    placeholderData: keepPreviousData,
  });

  const reemplazar = useMutation({
    mutationFn: (v: { key: string; file: File }) => reemplazarDataset(v.key, v.file, token),
    onSuccess: (data) => {
      setError(null);
      setResultado(data);
      setPagina(0);
      queryClient.invalidateQueries({ queryKey: ["datasets"] });
    },
    onError: (e) => {
      setResultado(null);
      setError(mensaje(e, "No se pudo reemplazar el dataset."));
    },
  });

  const eliminar = useMutation({
    mutationFn: (key: string) => eliminarDataset(key, token),
    onSuccess: (_d, key) => {
      setError(null);
      setResultado(null);
      setConfirmando(null);
      if (seleccionado === key) setSeleccionado(null);
      queryClient.invalidateQueries({ queryKey: ["datasets"] });
    },
    onError: (e) => setError(mensaje(e, "No se pudo eliminar el dataset.")),
  });

  const descargar = async (d: DatasetInfo) => {
    try {
      setError(null);
      await descargarDataset(d.key, d.archivo, token);
    } catch (e) {
      setError(mensaje(e, "No se pudo descargar el dataset."));
    }
  };

  const elegirArchivo = (key: string) => {
    if (!esAdmin) return;
    destinoRef.current = key;
    inputRef.current?.click();
  };

  const alSeleccionarArchivo = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    const key = destinoRef.current;
    e.target.value = ""; // permite volver a elegir el mismo archivo
    if (esAdmin && file && key) reemplazar.mutate({ key, file });
  };

  const datasets = lista.data?.datasets ?? [];
  const p = preview.data;
  const desde = !p || p.total === 0 ? 0 : pagina * LIMITE + 1;
  const hasta = p ? Math.min(p.total, (pagina + 1) * LIMITE) : 0;
  const ocupado = reemplazar.isPending || eliminar.isPending;

  return (
    <div className="space-y-6">
      <header>
        <h2 className="text-lg font-semibold">Datasets</h2>
        <p className="mt-1 max-w-2xl text-sm text-muted">
          Archivos CSV de referencia que usa el clasificador.
          {esAdmin
            ? " Al reemplazar uno se valida que conserve la misma estructura y se guarda una copia del anterior. Al eliminarlo se mueve a una papelera en el servidor, no se borra definitivamente."
            : " Puedes consultar su contenido y descargarlos."}
        </p>
      </header>

      {esAdmin && (
        <input ref={inputRef} type="file" accept=".csv,text/csv" className="hidden" onChange={alSeleccionarArchivo} />
      )}

      {error && <p className="text-sm text-danger">{error}</p>}
      {lista.isError && <p className="text-sm text-danger">No se pudo cargar la lista de datasets.</p>}

      {esAdmin && resultado && (
        <section className="space-y-1 border border-line bg-panel px-4 py-3 text-sm">
          <p className="text-paper">
            «{NOMBRES[resultado.key]?.titulo ?? resultado.key}» reemplazado: {num(resultado.filas)} filas.
          </p>
          <p className="text-xs text-muted">{APLICACION[resultado.aplicacion]}</p>
          {resultado.advertencias.map((a) => (
            <p key={a} className="text-xs text-paper">
              Aviso: {a}
            </p>
          ))}
        </section>
      )}

      <section className="border border-line bg-panel">
        <div className="divide-y divide-line">
          {lista.isLoading && <p className="px-4 py-6 text-center text-sm text-muted">Cargando…</p>}

          {datasets.map((d) => {
            const info = NOMBRES[d.key];
            const activo = seleccionado === d.key;
            return (
              <div key={d.key} className="px-4 py-3">
                <div className="flex flex-wrap items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm text-paper">
                      {info?.titulo ?? d.key}{" "}
                      <span className="ml-1 font-mono text-xs text-muted">{d.archivo}</span>
                    </p>
                    <p className="mt-0.5 text-xs text-muted">{info?.detalle}</p>
                    <p className="mt-1 text-xs text-muted">
                      {d.existe
                        ? `${num(d.filas)} filas · ${num(d.columnas?.length)} columnas · ${kb(d.tamano_bytes)} · modificado ${fechaHora(d.modificado)}`
                        : "El archivo no existe en el servidor."}
                    </p>
                    {d.error_lectura && <p className="mt-1 text-xs text-danger">{d.error_lectura}</p>}
                    <p className="mt-0.5 text-xs text-muted">{APLICACION[d.aplicacion]}</p>
                  </div>

                  <div className="flex shrink-0 flex-wrap items-center gap-1">
                    {d.existe && (
                      <>
                        <Button
                          variant="ghost"
                          onClick={() => {
                            setSeleccionado(activo ? null : d.key);
                            setPagina(0);
                          }}
                        >
                          {activo ? "Ocultar contenido" : "Ver contenido"}
                        </Button>
                        <Button variant="ghost" disabled={ocupado} onClick={() => descargar(d)}>
                          Descargar
                        </Button>
                      </>
                    )}

                    {esAdmin && (
                      <Button variant="ghost" disabled={ocupado} onClick={() => elegirArchivo(d.key)}>
                        {reemplazar.isPending && destinoRef.current === d.key
                          ? "Subiendo…"
                          : d.existe
                            ? "Reemplazar"
                            : "Cargar"}
                      </Button>
                    )}

                    {esAdmin &&
                      d.existe &&
                      (confirmando === d.key ? (
                        <span className="flex items-center gap-1 text-xs text-muted">
                          ¿Mover a la papelera?
                          <Button variant="ghost" disabled={ocupado} onClick={() => eliminar.mutate(d.key)}>
                            Confirmar
                          </Button>
                          <Button variant="ghost" onClick={() => setConfirmando(null)}>
                            Cancelar
                          </Button>
                        </span>
                      ) : (
                        <Button variant="ghost" disabled={ocupado} onClick={() => setConfirmando(d.key)}>
                          Eliminar
                        </Button>
                      ))}
                  </div>
                </div>

                {activo && (
                  <div className="mt-3">
                    {preview.isError && <p className="text-sm text-danger">No se pudo cargar el contenido.</p>}

                    {p && (
                      <>
                        <div className="max-h-[28rem] overflow-auto border border-line">
                          <table className="w-full text-left text-xs">
                            <thead className="sticky top-0 bg-panel text-muted">
                              <tr>
                                {p.columnas.map((c) => (
                                  <th key={c} className="border-b border-line px-3 py-1.5 font-normal">
                                    {c}
                                  </th>
                                ))}
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-line">
                              {p.filas.map((fila, i) => (
                                <tr key={i}>
                                  {p.columnas.map((c) => (
                                    <td key={c} className="px-3 py-1.5 align-top text-paper">
                                      <Celda valor={fila[c]} />
                                    </td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>

                        <div className="mt-3 flex items-center justify-between">
                          <p className="text-xs text-muted">
                            {num(desde)}–{num(hasta)} de {num(p.total)}
                          </p>
                          <div className="flex gap-2">
                            <Button variant="ghost" disabled={pagina === 0} onClick={() => setPagina((x) => x - 1)}>
                              Anterior
                            </Button>
                            <Button variant="ghost" disabled={hasta >= p.total} onClick={() => setPagina((x) => x + 1)}>
                              Siguiente
                            </Button>
                          </div>
                        </div>
                      </>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}

function Celda({ valor }: { valor: string | string[] | undefined }) {
  if (Array.isArray(valor)) {
    if (valor.length === 0) return <span className="text-muted">—</span>;
    return (
      <details>
        <summary className="cursor-pointer text-muted hover:text-paper">
          {valor.length} {valor.length === 1 ? "categoría" : "categorías"}
        </summary>
        <ul className="mt-1 space-y-0.5 font-mono">
          {valor.map((c, i) => (
            <li key={i}>{c}</li>
          ))}
        </ul>
      </details>
    );
  }
  return <>{valor || <span className="text-muted">—</span>}</>;
}