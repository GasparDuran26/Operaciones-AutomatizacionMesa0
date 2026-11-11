import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../lib/auth";

interface Props {
  rolesPermitidos?: Array<"admin" | "revisor" | "lectura">;
}

export function ProtectedRoute({ rolesPermitidos }: Props) {
  const { usuario, cargando } = useAuth();
  const location = useLocation();

  if (cargando) {
    return (
      <div className="flex h-screen items-center justify-center text-sm text-muted">
        Cargando…
      </div>
    );
  }

  if (!usuario) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  if (rolesPermitidos && !rolesPermitidos.includes(usuario.role)) {
    return <Navigate to="/" replace />;
  }

  return <Outlet />;
}
