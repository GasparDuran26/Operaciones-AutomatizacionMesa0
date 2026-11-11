import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";

interface ConfigItem {
  clave: string;
  valor: string;
  actualizado_en: string;
}

export default function Configuracion() {
  const { token, usuario } = useAuth();
  const queryClient = useQueryClient();
  const puedeEditar = usuario?.role === "admin";
  console.log("usuario:", usuario, "puedeEditar:", puedeEditar);

  const { data, isLoading, isError } = useQuery({
    queryKey: ["config"],
    queryFn: () => api.get<ConfigItem[]>("/config", token),
  });

  return (
    <div>
      <h2 className="text-lg font-semibold">Configuración</h2>
      <p className="mt-1 text-sm text-muted">
        Umbral de confianza y variables del pipeline de reentrenamiento.
      </p>

      {isLoading && <p className="mt-6 text-sm text-muted">Cargando…</p>}
      {isError && <p className="mt-6 text-sm text-danger">No se pudo cargar la configuración.</p>}

      {data && (
        <div className="mt-6 divide-y divide-line border border-line bg-panel">
          {data.map((item) => (
            <FilaConfig
              key={item.clave}
              item={item}
              editable={puedeEditar}
              token={token}
              onGuardado={() => queryClient.invalidateQueries({ queryKey: ["config"] })}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function FilaConfig({
  item,
  editable,
  token,
  onGuardado,
}: {
  item: ConfigItem;
  editable: boolean;
  token: string | null;
  onGuardado: () => void;
}) {
  const [valor, setValor] = useState(item.valor);
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () => api.put(`/config/${item.clave}`, { valor }, token),
    onSuccess: () => {
      setError(null);
      onGuardado();
    },
    onError: (err) => {
      setError(err instanceof ApiError ? err.message : "No se pudo guardar.");
    },
  });

  const modificado = valor !== item.valor;

  return (
    <div className="flex items-center gap-4 px-4 py-3">
      <div className="w-56 shrink-0">
        <p className="font-mono text-sm text-paper">{item.clave}</p>
        <p className="text-xs text-muted">
          actualizado {new Date(item.actualizado_en).toLocaleString()}
        </p>
      </div>

      {editable ? (
        <>
          <Input
            value={valor}
            onChange={(e) => setValor(e.target.value)}
            className="max-w-[10rem] font-mono"
          />
          <Button
            variant="ghost"
            disabled={!modificado || mutation.isPending}
            onClick={() => mutation.mutate()}
          >
            {mutation.isPending ? "Guardando…" : "Guardar"}
          </Button>
          {error && <span className="text-sm text-danger">{error}</span>}
        </>
      ) : (
        <p className="font-mono text-sm text-paper">{item.valor}</p>
      )}
    </div>
  );
}