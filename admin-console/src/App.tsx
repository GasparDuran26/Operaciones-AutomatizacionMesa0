import { Routes, Route } from "react-router-dom";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Historial from "./pages/Historial";
import Modelos from "./pages/Modelos";
import Configuracion from "./pages/Configuracion";
import Usuarios from "./pages/Usuarios";
import Revision from "./pages/Revision";
import RevisionCorregir from "./pages/RevisionCorregir";
import { Layout } from "./components/Layout";
import { ProtectedRoute } from "./components/ProtectedRoute";
import ErroresAuto from "./pages/ErroresAuto";
import Datasets from "./pages/Datasets";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />

      <Route element={<ProtectedRoute />}>
        <Route element={<Layout />}>
          <Route path="/" element={<Dashboard />} />
          <Route path="/historial" element={<Historial/>} />
          <Route path="/revision" element={<Revision />} />
          <Route path="/revision/:id/corregir" element={<RevisionCorregir />} />
          <Route path="/modelos" element={<Modelos />} />
          <Route path="/erroresauto" element={<ErroresAuto/>} />
          <Route path="/datasets" element={<Datasets/>} />
          <Route path="/configuracion" element={<Configuracion />} />

          <Route element={<ProtectedRoute rolesPermitidos={["admin"]} />}>
            <Route path="/usuarios" element={<Usuarios />} />
          </Route>
        </Route>
      </Route>
    </Routes>
  );
}