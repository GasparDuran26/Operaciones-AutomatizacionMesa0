export const API_ADMIN_URL = import.meta.env.VITE_API_ADMIN_URL ?? "http://localhost:8002";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function mensajeDetalle(detail: unknown, porDefecto: string): string {
  if (typeof detail === "string") return detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const d = detail as Record<string, unknown>;
    const partes = [typeof d.error === "string" ? d.error : "Error de validación"];
    for (const k of ["esperadas", "recibidas", "columnas"]) {
      const v = d[k];
      if (Array.isArray(v)) {
        partes.push(`${k}: ${v.slice(0, 12).join(", ")}${v.length > 12 ? "…" : ""}`);
      }
    }
    return partes.join(" · ");
  }
  return porDefecto;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const res = await fetch(`${API_ADMIN_URL}${path}`, { ...options, headers });

  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = mensajeDetalle(body.detail, detail);
    } catch {
      // respuesta sin cuerpo JSON, se usa statusText
    }
    throw new ApiError(res.status, detail);
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string, token?: string | null) =>
    request<T>(path, { method: "GET" }, token),
  post: <T>(path: string, body?: unknown, token?: string | null) =>
    request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }, token),
  put: <T>(path: string, body?: unknown, token?: string | null) =>
    request<T>(path, { method: "PUT", body: body ? JSON.stringify(body) : undefined }, token),
  patch: <T>(path: string, body?: unknown, token?: string | null) =>
    request<T>(path, { method: "PATCH", body: body ? JSON.stringify(body) : undefined }, token),
  delete: <T>(path: string, token?: string | null) =>
    request<T>(path, { method: "DELETE" }, token),
  putForm: <T>(path: string, form: FormData, token?: string | null) =>
    request<T>(path, { method: "PUT", body: form }, token),
};

export async function descargarArchivo(path: string, nombre: string, token?: string | null) {
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const res = await fetch(`${API_ADMIN_URL}${path}`, { headers });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = mensajeDetalle((await res.json()).detail, detail);
    } catch {
      // sin cuerpo JSON
    }
    throw new ApiError(res.status, detail);
  }

  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = nombre;
  a.click();
  URL.revokeObjectURL(url);
}
