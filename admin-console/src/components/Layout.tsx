import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { Button } from "./ui/Button";

interface NavItem {
  to: string;
  label: string;
  soloAdmin?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Resumen" },
  { to: "/historial", label: "Historial de predicciones"},
  { to: "/revision", label: "Cola de revisión" },
  { to: "/modelos", label: "Modelos" },
  { to: "/erroresauto", label: "Errores"},
  { to: "/datasets", label: "Datasets"},
  { to: "/configuracion", label: "Configuración" },
  { to: "/usuarios", label: "Usuarios", soloAdmin: true },
];

export function Layout() {
  const { usuario, logout } = useAuth();

  return (
    <div className="flex min-h-screen">
      <aside className="flex w-56 shrink-0 flex-col border-r border-line bg-panel px-4 py-6">
        <div className="mb-8">
          <span className="block h-2 w-8 bg-signal" />
          <h1 className="mt-3 text-base font-semibold">Consola ML</h1>
        </div>

        <nav className="flex-1 space-y-1">
          {NAV_ITEMS
            .filter((item) => !item.soloAdmin || usuario?.role === "admin")
            .map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) =>
                  `block rounded-sm px-3 py-2 text-sm transition-colors ${
                    isActive ? "bg-signal/15 text-signal" : "text-muted hover:text-paper"
                  }`
                }
              >
                {item.label}
              </NavLink>
            ))}
        </nav>

        <div className="border-t border-line pt-4">
          <p className="text-sm text-paper">{usuario?.username}</p>
          <p className="text-xs text-muted">rol {usuario?.role}</p>
          <Button variant="ghost" onClick={logout} className="mt-3 w-full">
            Cerrar sesión
          </Button>
        </div>
      </aside>

      <main className="flex-1 px-8 py-8">
        <Outlet />
      </main>
    </div>
  );
}