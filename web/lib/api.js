"use client";

export function getToken() {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem("token_api");
}

export function setToken(t) {
  window.localStorage.setItem("token_api", t);
}

export function clearToken() {
  window.localStorage.removeItem("token_api");
}

export async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  const t = getToken();
  if (t) headers.Authorization = `Bearer ${t}`;
  const r = await fetch(path, { ...opts, headers });
  if (r.status === 401) {
    clearToken();
    throw new Error("Sessão expirada ou token inválido.");
  }
  const body = await r.json();
  if (!r.ok || !body.success) throw new Error(body.detail || body.message || `Erro ${r.status}`);
  return body.data;
}

export async function baixar(path, nome) {
  const r = await fetch(path, { headers: { Authorization: `Bearer ${getToken()}` } });
  const blob = await r.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = nome;
  a.click();
  URL.revokeObjectURL(url);
}

const brl = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });
const num = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });

export const fmt = {
  brl: (v) => (v == null ? "—" : brl.format(v)),
  pct: (v) => (v == null ? "—" : `${num.format(v)}%`),
  num: (v) => (v == null ? "—" : num.format(v)),
  comp: (c) => {
    if (!c) return "—";
    if (c.endsWith("00")) return c.slice(0, 4);
    const m = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
    return `${m[Number(c.slice(4)) - 1] || c.slice(4)}/${c.slice(0, 4)}`;
  },
};

export const SEVERIDADE = { critica: "Crítica", alta: "Alta", media: "Média" };
