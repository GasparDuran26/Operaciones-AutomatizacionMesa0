import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../lib/auth";
import { api, ApiError } from "../lib/api";
import { Button } from "../components/ui/Button";

// ---------- Tipos (espejo de usuarios.py) ----------

interface Usuario {
  id: number;
  username: string;
  role: string | null;
  is_active: boolean | null;
  created_at: string | null;
  tickets_revisados: number;
  ultima_revision: string | null;
  es_actual: boolean;
}

interface ListadoUsuarios {
  total: number;
  items: Usuario[];
}

interface ResumenUsuarios {
  total: number;
  activos: number;
  inactivos: number;
  por_rol: { role: string | null; total: number }[];
}

type Estado = "todos" | "activos" | "inactivos";

// ---------- Constantes y helpers ----------

const ESTADOS: { id: Estado; etiqueta: string }[] = [
  { id: "todos", etiqueta: "Todos" },
  { id: "activos", etiqueta: "Activos" },
  { id: "inactivos", etiqueta: "Inactivos" },
];

const num = (n: number | null | undefined) => (n ?? 0).toLocaleString("es-MX");

const fecha = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleDateString("es-MX", { day: "2-digit", month: "short", year: "numeric" })
    : "—";

const mensajeError = (err: unknown, porDefecto: string) =>
  err instanceof ApiError ? err.message : porDefecto;

// ---------- Pantalla ----------

export default function Usuarios() {
  const { token } = useAuth();
  const queryClient = useQueryClient();

  const [estado, setEstado] = useState<Estado>("todos");
  const [rol, setRol] = useState<string | null>(null);
  const [busquedaInput, setBusquedaInput] = useState("");
  const [busqueda, setBusqueda] = useState("");

  const [mostrarForm, setMostrarForm] = useState(false);
  const [nuevoUsername, setNuevoUsername] = useState("");
  const [nuevoPassword, setNuevoPassword] = useState("");
  const [nuevoRol, setNuevoRol] = useState("");

  const [passwordAbierto, setPasswordAbierto] = useState<number | null>(null);
  const [passwordNueva, setPasswordNueva] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  // La búsqueda espera un momento después de dejar de escribir antes de consultar.
  useEffect(() => {
    const t = setTimeout(() => setBusqueda(busquedaInput.trim()), 350);
    return () => clearTimeout(t);
  }, [busquedaInput]);

  const resumen = useQuery({
    queryKey: ["usuarios", "resumen"],
    queryFn: () => api.get<ResumenUsuarios>("/usuarios/resumen", token),
  });

  const roles = useQuery({
    queryKey: ["usuarios", "roles"],
    queryFn: () => api.get<{ roles: string[] }>("/usuarios/roles", token),
  });

  const { data, isLoading, isError } = useQuery({
    queryKey: ["usuarios", "lista", estado, rol, busqueda],
    queryFn: () => {
      const params = new URLSearchParams({ estado });
      if (rol) params.set("role", rol);
      if (busqueda) params.set("buscar", busqueda);
      return api.get<ListadoUsuarios>(`/usuarios?${params.toString()}`, token);
    },
  });

  const refrescar = () => queryClient.invalidateQueries({ queryKey: ["usuarios"] });

  const crearMutation = useMutation({
    mutationFn: (v: { username: string; password: string; role: string }) =>
      api.post<Usuario>("/usuarios", v, token),
    onSuccess: (u) => {
      setError(null);
      setAviso(`Usuario «${u.username}» creado.`);
      setNuevoUsername("");
      setNuevoPassword("");
      setMostrarForm(false);
      refrescar();
    },
    onError: (err) => {
      setAviso(null);
      setError(mensajeError(err, "No se pudo crear el usuario."));
    },
  });

  const rolMutation = useMutation({
    mutationFn: (v: { id: number; role: string }) =>
      api.post<Usuario>(`/usuarios/${v.id}/rol`, { role: v.role }, token),
    onSuccess: (u) => {
      setError(null);
      setAviso(`Rol de «${u.username}» actualizado.`);
      refrescar();
    },
    onError: (err) => {
      setAviso(null);
      setError(mensajeError(err, "No se pudo cambiar el rol."));
    },
  });

  const activoMutation = useMutation({
    mutationFn: (v: { id: number; is_active: boolean }) =>
      api.post<Usuario>(`/usuarios/${v.id}/activo`, { is_active: v.is_active }, token),
    onSuccess: (u) => {
      setError(null);
      setAviso(`«${u.username}» ahora está ${u.is_active ? "activo" : "inactivo"}.`);
      refrescar();
    },
    onError: (err) => {
      setAviso(null);
      setError(mensajeError(err, "No se pudo cambiar el estado."));
    },
  });

  const passwordMutation = useMutation({
    mutationFn: (v: { id: number; username: string; password: string }) =>
      api.post<{ status: string }>(`/usuarios/${v.id}/password`, { password: v.password }, token),
    onSuccess: (_r, v) => {
      setError(null);
      setAviso(`Contraseña de «${v.username}» actualizada.`);
      setPasswordAbierto(null);
      setPasswordNueva("");
    },
    onError: (err) => {
      setAviso(null);
      setError(mensajeError(err, "No se pudo cambiar la contraseña."));
    },
  });

  const ocupado =
    crearMutation.isPending ||
    rolMutation.isPending ||
    activoMutation.isPending ||
    passwordMutation.isPending;

  const listaRoles = roles.data?.roles ?? [];
  const rolParaCrear = nuevoRol || listaRoles[0] || "";
  const items = data?.items ?? [];
  const r = resumen.data;

  const puedeCrear =
    nuevoUsername.trim().length >= 3 && nuevoPassword.length >= 8 && rolParaCrear !== "" && !ocupado;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">Usuarios</h2>
          <p className="mt-1 max-w-2xl text-sm text-muted">
            Cuentas que pueden entrar a la consola y a la API. Las cuentas no se borran: si alguien
            ya no debe acceder, desactívala, así se conserva el historial de sus revisiones. Ten
            cuidado con las cuentas que usan los servicios (como la de la automatización por lotes):
            desactivarlas o cambiarles la contraseña las deja sin acceso.
          </p>
        </div>
        <Button onClick={() => setMostrarForm((v) => !v)}>
          {mostrarForm ? "Cancelar" : "Nuevo usuario"}
        </Button>
      </header>

      {resumen.isError && <p className="text-sm text-danger">No se pudo cargar el resumen.</p>}

      {r && (
        <section className="flex flex-wrap items-end gap-x-10 gap-y-3 border border-line bg-panel px-5 py-5">
          <div>
            <p className="font-mono text-4xl text-paper">{num(r.activos)}</p>
            <p className="mt-1 text-sm text-muted">{r.activos === 1 ? "cuenta activa" : "cuentas activas"}</p>
          </div>
          <div>
            <p className="font-mono text-2xl text-paper">{num(r.inactivos)}</p>
            <p className="mt-1 text-sm text-muted">{r.inactivos === 1 ? "inactiva" : "inactivas"}</p>
          </div>
          <div>
            <p className="font-mono text-2xl text-paper">{num(r.total)}</p>
            <p className="mt-1 text-sm text-muted">en total</p>
          </div>
        </section>
      )}

      {mostrarForm && (
        <section className="space-y-4 border border-line bg-panel p-5">
          <h3 className="text-sm font-semibold">Nuevo usuario</h3>
          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor="nuevo-username" className="text-xs text-muted">
                Usuario
              </label>
              <input
                id="nuevo-username"
                value={nuevoUsername}
                onChange={(e) => setNuevoUsername(e.target.value)}
                autoComplete="off"
                className="mt-1 w-full border border-line bg-panel px-3 py-2 font-mono text-sm text-paper"
              />
              <p className="mt-1 text-xs text-muted">Letras, números, punto, guion y @.</p>
            </div>
            <div>
              <label htmlFor="nuevo-password" className="text-xs text-muted">
                Contraseña
              </label>
              <input
                id="nuevo-password"
                type="password"
                value={nuevoPassword}
                onChange={(e) => setNuevoPassword(e.target.value)}
                autoComplete="new-password"
                className="mt-1 w-full border border-line bg-panel px-3 py-2 font-mono text-sm text-paper"
              />
              <p className="mt-1 text-xs text-muted">Mínimo 8 caracteres.</p>
            </div>
            <div>
              <label htmlFor="nuevo-rol" className="text-xs text-muted">
                Rol
              </label>
              <select
                id="nuevo-rol"
                value={rolParaCrear}
                onChange={(e) => setNuevoRol(e.target.value)}
                className="mt-1 w-full border border-line bg-panel px-3 py-2 font-mono text-sm text-paper"
              >
                {listaRoles.map((x) => (
                  <option key={x} value={x}>
                    {x}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <Button
            disabled={!puedeCrear}
            onClick={() =>
              crearMutation.mutate({
                username: nuevoUsername.trim(),
                password: nuevoPassword,
                role: rolParaCrear,
              })
            }
          >
            {crearMutation.isPending ? "Creando…" : "Crear usuario"}
          </Button>
        </section>
      )}

      {/* Filtros */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex gap-1">
            {ESTADOS.map((e) => (
              <Chip key={e.id} activo={estado === e.id} onClick={() => setEstado(e.id)}>
                {e.etiqueta}
              </Chip>
            ))}
          </div>
          <input
            type="search"
            value={busquedaInput}
            onChange={(e) => setBusquedaInput(e.target.value)}
            placeholder="Buscar por usuario"
            aria-label="Buscar usuarios"
            className="ml-auto w-64 max-w-full border border-line bg-panel px-3 py-1.5 text-sm text-paper placeholder:text-muted"
          />
        </div>

        {r && r.por_rol.length > 1 && (
          <div className="flex flex-wrap gap-1.5">
            <Chip activo={rol === null} onClick={() => setRol(null)}>
              Todos los roles
            </Chip>
            {r.por_rol.map((p) => (
              <Chip
                key={p.role ?? "sin-rol"}
                activo={rol === p.role}
                onClick={() => setRol(rol === p.role ? null : p.role)}
              >
                {p.role ?? "sin rol"} <span className="font-mono text-xs text-muted">{num(p.total)}</span>
              </Chip>
            ))}
          </div>
        )}
      </section>

      {error && <p className="text-sm text-danger">{error}</p>}
      {aviso && !error && <p className="text-sm text-paper">{aviso}</p>}
      {isError && <p className="text-sm text-danger">No se pudo cargar la lista de usuarios.</p>}

      {/* Lista */}
      <section className="divide-y divide-line border border-line bg-panel">
        {isLoading && <p className="px-4 py-6 text-center text-sm text-muted">Cargando…</p>}

        {items.map((u) => (
          <FilaUsuario
            key={u.id}
            u={u}
            roles={listaRoles}
            ocupado={ocupado}
            passwordAbierto={passwordAbierto === u.id}
            passwordNueva={passwordNueva}
            onPasswordNueva={setPasswordNueva}
            onAbrirPassword={() => {
              setPasswordNueva("");
              setPasswordAbierto(passwordAbierto === u.id ? null : u.id);
            }}
            onGuardarPassword={() =>
              passwordMutation.mutate({ id: u.id, username: u.username, password: passwordNueva })
            }
            onCambiarRol={(role) => rolMutation.mutate({ id: u.id, role })}
            onCambiarActivo={(activo) => {
              if (
                !activo &&
                !window.confirm(
                  `¿Desactivar a «${u.username}»? Ya no podrá iniciar sesión ni usar la API.`
                )
              ) {
                return;
              }
              activoMutation.mutate({ id: u.id, is_active: activo });
            }}
          />
        ))}

        {!isLoading && !isError && items.length === 0 && (
          <p className="px-4 py-6 text-center text-sm text-muted">No hay usuarios con estos filtros.</p>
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

function FilaUsuario({
  u,
  roles,
  ocupado,
  passwordAbierto,
  passwordNueva,
  onPasswordNueva,
  onAbrirPassword,
  onGuardarPassword,
  onCambiarRol,
  onCambiarActivo,
}: {
  u: Usuario;
  roles: string[];
  ocupado: boolean;
  passwordAbierto: boolean;
  passwordNueva: string;
  onPasswordNueva: (v: string) => void;
  onAbrirPassword: () => void;
  onGuardarPassword: () => void;
  onCambiarRol: (role: string) => void;
  onCambiarActivo: (activo: boolean) => void;
}) {
  const activo = u.is_active === true;
  // Si el rol guardado ya no está en la lista, se muestra igual para no esconderlo.
  const opcionesRol = u.role && !roles.includes(u.role) ? [u.role, ...roles] : roles;

  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-2">
            <span className={`font-mono text-sm ${activo ? "text-paper" : "text-muted"}`}>{u.username}</span>
            {u.es_actual && (
              <span className="border border-line px-1.5 py-0.5 text-xs text-muted">tu cuenta</span>
            )}
            {!activo && (
              <span className="border border-line px-1.5 py-0.5 text-xs text-muted">inactiva</span>
            )}
          </p>
          <p className="mt-0.5 text-xs text-muted">
            Creada el {fecha(u.created_at)} ·{" "}
            {u.tickets_revisados > 0
              ? `${num(u.tickets_revisados)} ${u.tickets_revisados === 1 ? "ticket revisado" : "tickets revisados"}, el último el ${fecha(u.ultima_revision)}`
              : "sin revisiones"}
          </p>
        </div>

        <select
          aria-label={`Rol de ${u.username}`}
          value={u.role ?? ""}
          disabled={ocupado || u.es_actual}
          title={u.es_actual ? "No puedes cambiar tu propio rol" : undefined}
          onChange={(e) => onCambiarRol(e.target.value)}
          className="border border-line bg-panel px-2 py-1.5 font-mono text-xs text-paper disabled:opacity-50"
        >
          {!u.role && <option value="">sin rol</option>}
          {opcionesRol.map((x) => (
            <option key={x} value={x}>
              {x}
            </option>
          ))}
        </select>

        <Button variant="ghost" disabled={ocupado} onClick={onAbrirPassword}>
          {passwordAbierto ? "Cancelar" : "Contraseña"}
        </Button>
        <Button
          variant="ghost"
          disabled={ocupado || (u.es_actual && activo)}
          onClick={() => onCambiarActivo(!activo)}
        >
          {activo ? "Desactivar" : "Activar"}
        </Button>
      </div>

      {passwordAbierto && (
        <div className="flex flex-wrap items-center gap-3 border-t border-line px-4 py-3">
          <label htmlFor={`password-${u.id}`} className="text-xs text-muted">
            Nueva contraseña para {u.username}
          </label>
          <input
            id={`password-${u.id}`}
            type="password"
            value={passwordNueva}
            onChange={(e) => onPasswordNueva(e.target.value)}
            autoComplete="new-password"
            className="w-64 border border-line bg-panel px-3 py-1.5 font-mono text-sm text-paper"
          />
          <Button disabled={ocupado || passwordNueva.length < 8} onClick={onGuardarPassword}>
            Guardar contraseña
          </Button>
          <span className="text-xs text-muted">Mínimo 8 caracteres.</span>
        </div>
      )}
    </div>
  );
}