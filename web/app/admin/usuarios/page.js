"use client";

import { useCallback, useEffect, useState } from "react";
import Shell from "../../Shell";
import { api } from "@/lib/api";

const PERFIS = {
  admin: "Administrador: usuários, municípios e cargas",
  gestor: "Gestor: resolve alertas, exporta e gera links",
  leitor: "Leitor: só consulta",
};

function Usuarios() {
  const [lista, setLista] = useState(null);
  const [form, setForm] = useState({ nome: "", email: "", perfil: "leitor" });
  const [aviso, setAviso] = useState(null);
  const [erro, setErro] = useState(null);

  const carregar = useCallback(() => api("/api/v1/usuarios").then(setLista).catch((e) => setErro(e.message)), []);
  useEffect(() => { carregar(); }, [carregar]);

  async function acao(fn) {
    setErro(null);
    setAviso(null);
    try {
      await fn();
      carregar();
    } catch (e) {
      setErro(e.message);
    }
  }

  const json = (body) => ({ headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

  return (
    <>
      <h1>Usuários e perfis</h1>
      <div className="sub">Usuários novos recebem uma senha provisória e são obrigados a criar a própria senha no primeiro acesso.</div>

      <div className="card" style={{ marginBottom: 16 }}>
        <form className="barra" style={{ margin: 0 }} onSubmit={(e) => {
          e.preventDefault();
          acao(async () => {
            const r = await api("/api/v1/usuarios", { method: "POST", ...json(form) });
            setAviso(`Usuário ${r.email} criado. Senha provisória: ${r.senha_provisoria} (exibida só agora).`);
            setForm({ nome: "", email: "", perfil: "leitor" });
          });
        }}>
          <input placeholder="nome" value={form.nome} onChange={(e) => setForm({ ...form, nome: e.target.value })} required />
          <input type="email" placeholder="e-mail" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} required />
          <select value={form.perfil} onChange={(e) => setForm({ ...form, perfil: e.target.value })}>
            {Object.entries(PERFIS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <button type="submit">Adicionar usuário</button>
        </form>
      </div>
      {aviso && <div className="card" style={{ marginBottom: 14, borderColor: "var(--accent)" }}>{aviso}</div>}
      {erro && <div className="erro" style={{ marginBottom: 14 }}>{erro}</div>}

      {!lista ? <div className="vazio">Carregando…</div> : (
        <table>
          <thead><tr><th>Nome</th><th>E-mail</th><th>Perfil</th><th>Situação</th><th>Último acesso</th><th></th></tr></thead>
          <tbody>{lista.map((u) => (
            <tr key={u.id}>
              <td>{u.nome}</td>
              <td>{u.email}</td>
              <td>
                <select value={u.perfil} onChange={(e) => acao(() => api(`/api/v1/usuarios/${u.id}`, { method: "PATCH", ...json({ perfil: e.target.value }) }))}>
                  {Object.keys(PERFIS).map((k) => <option key={k} value={k}>{k}</option>)}
                </select>
              </td>
              <td>{!u.ativo ? "inativo" : u.troca_senha ? "aguardando troca de senha" : "ativo"}</td>
              <td>{u.ultimo_acesso ? new Date(u.ultimo_acesso).toLocaleString("pt-BR") : "nunca"}</td>
              <td className="barra" style={{ margin: 0 }}>
                <button className="sec" onClick={() => acao(async () => {
                  const r = await api(`/api/v1/usuarios/${u.id}/redefinir-senha`, { method: "POST" });
                  setAviso(`Nova senha provisória de ${u.email}: ${r.senha_provisoria} (exibida só agora).`);
                })}>Redefinir senha</button>
                <button className="sec" onClick={() => acao(() => api(`/api/v1/usuarios/${u.id}`, { method: "PATCH", ...json({ ativo: !u.ativo }) }))}>
                  {u.ativo ? "Desativar" : "Reativar"}
                </button>
              </td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </>
  );
}

export default function Page() {
  return <Shell perfil="admin"><Usuarios /></Shell>;
}
