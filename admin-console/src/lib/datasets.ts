import { api, descargarArchivo } from "./api";

export interface DatasetInfo {
  key: string;
  archivo: string;
  existe: boolean;
  aplicacion: "inmediata" | "reentrenamiento";
  filas?: number;
  columnas?: string[];
  tamano_bytes?: number;
  modificado?: string;
  error_lectura?: string;
}

export interface PreviewDataset {
  key: string;
  total: number;
  offset: number;
  limit: number;
  columnas: string[];
  filas: Record<string, string | string[]>[];
}

export interface ResultadoReemplazo {
  status: string;
  key: string;
  filas: number;
  backup: string | null;
  advertencias: string[];
  aplicacion: "inmediata" | "reentrenamiento";
}

export const descargarDataset = (key: string, archivo: string, token?: string | null) =>
  descargarArchivo(`/datasets/${key}/download`, archivo, token);

export function reemplazarDataset(key: string, file: File, token?: string | null) {
  const form = new FormData();
  form.append("archivo", file);
  return api.putForm<ResultadoReemplazo>(`/datasets/${key}`, form, token);
}

export const eliminarDataset = (key: string, token?: string | null) =>
  api.delete<{ status: string; key: string; papelera: string }>(`/datasets/${key}`, token);