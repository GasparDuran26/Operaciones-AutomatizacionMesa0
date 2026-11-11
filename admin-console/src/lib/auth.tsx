import { createContext, useContext, useEffect, useState, ReactNode } from "react";
import { api } from "./api";

type Role = "admin" | "revisor" | "lectura";

interface Usuario {
  username: string;
  role: Role;
}

interface LoginResponse {
  access_token: string;
  token_type: string;
  role: Role;
}

interface AuthContextValue {
  usuario: Usuario | null;
  token: string | null;
  cargando: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const TOKEN_KEY = "consola_ml_token";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_KEY));
  const [usuario, setUsuario] = useState<Usuario | null>(null);
  const [cargando, setCargando] = useState(true);

  useEffect(() => {
    if (!token) {
      setUsuario(null);
      setCargando(false);
      return;
    }
    api
      .get<Usuario>("/auth/me", token)
      .then(setUsuario)
      .catch(() => {
        // token expirado o inválido: se limpia la sesión guardada
        localStorage.removeItem(TOKEN_KEY);
        setToken(null);
        setUsuario(null);
      })
      .finally(() => setCargando(false));
  }, [token]);

  async function login(username: string, password: string) {
    const data = await api.post<LoginResponse>("/auth/login", { username, password });
    localStorage.setItem(TOKEN_KEY, data.access_token);
    setToken(data.access_token);
    const me = await api.get<Usuario>("/auth/me", data.access_token);
    setUsuario(me);
  }

  function logout() {
    localStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setUsuario(null);
  }

  return (
    <AuthContext.Provider value={{ usuario, token, cargando, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth debe usarse dentro de <AuthProvider>");
  return ctx;
}
