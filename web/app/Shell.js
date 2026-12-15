"use client";

import Link from "next/link";
import { createContext, useContext, useEffect, useState } from "react";
import { api, clearToken, getToken, setToken } from "@/lib/api";

const UsuarioCtx = createContext(null);
export const useUsuario = () => useContext(UsuarioCtx);

function Login({ onEntrar }) {
  const [email, setEmail] = useState("");
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState(null);

  async function entrar(e) {
    e.preventDefault();
    setErro(null);
    try {
      const r = await fetch("/api/v1/auth/login", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, senha }),
      });
      const b = await r.json();
      if (!r.ok) throw new Error(b.detail || "Não foi possível entrar.");
      setToken(b.data.token);
      onEntrar();
    } catch (err) {
      setErro(err.message);
    }
  }

  return (
    <main style={{ maxWidth: 400, paddingTop: 90 }}>
      <h1>Painel de gestão da saúde municipal</h1>
      <p className="sub">Entre com seu e-mail e senha.</p>
      <form onSubmit={entrar} style={{ display: "grid", gap: 10 }}>
        <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="e-mail" required />
        <input type="password" autoComplete="current-password" value={senha} onChange={(e) => setSenha(e.target.value)} placeholder="senha" required />
        <button type="submit">Entrar</button>
        {erro && <div className="erro">{erro}</div>}
      </form>
    </main>
  );
}

function TrocarSenha({ onPronto, obrigatoria }) {
  const [atual, setAtual] = useState("");
  const [nova, setNova] = useState("");
  const [conf, setConf] = useState("");
  const [erro, setErro] = useState(null);

  async function salvar(e) {
    e.preventDefault();
    setErro(null);
    if (nova !== conf) return setErro("A confirmação não confere com a nova senha.");
    try {
      await api("/api/v1/auth/trocar-senha", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ senha_atual: atual, nova_senha: nova }),
      });
      onPronto();
    } catch (err) {
      setErro(err.message);
    }
  }

  return (
    <main style={{ maxWidth: 400, paddingTop: 90 }}>
      <h1>Crie uma nova senha</h1>
      <p className="sub">{obrigatoria ? "Este é o seu primeiro acesso ou sua senha foi redefinida. Para continuar, crie uma senha nova." : "Troque sua senha de acesso."} Use pelo menos 8 caracteres, com letras e números.</p>
      <form onSubmit={salvar} style={{ display: "grid", gap: 10 }}>
        <input type="password" autoComplete="current-password" value={atual} onChange={(e) => setAtual(e.target.value)} placeholder="senha atual" required />
        <input type="password" autoComplete="new-password" value={nova} onChange={(e) => setNova(e.target.value)} placeholder="nova senha" required />
        <input type="password" autoComplete="new-password" value={conf} onChange={(e) => setConf(e.target.value)} placeholder="confirme a nova senha" required />
        <button type="submit">Salvar e continuar</button>
        {erro && <div className="erro">{erro}</div>}
      </form>
    </main>
  );
}

/** Moldura das telas autenticadas: login, troca obrigatória de senha e menu por perfil. */
export default function Shell({ children, perfil }) {
  const [usuario, setUsuario] = useState(undefined);
  const [trocando, setTrocando] = useState(false);

  async function carregar() {
    if (!getToken()) return setUsuario(null);
    try {
      setUsuario(await api("/api/v1/auth/me"));
    } catch {
      setUsuario(null);
    }
  }

  useEffect(() => { carregar(); }, []);

  async function sair() {
    await fetch("/api/v1/auth/logout", { method: "POST", headers: { Authorization: `Bearer ${getToken()}` } });
    clearToken();
    setUsuario(null);
  }

  if (usuario === undefined) return null;
  if (usuario === null) return <Login onEntrar={carregar} />;
  if (usuario.troca_senha || trocando)
    return <TrocarSenha obrigatoria={usuario.troca_senha} onPronto={() => { setTrocando(false); carregar(); }} />;

  const admin = usuario.perfil === "admin";
  const permitido = !perfil || perfil === usuario.perfil || admin;

  return (
    <UsuarioCtx.Provider value={usuario}>
      <header className="top">
        <span className="marca">Saúde Municipal</span>
        <nav>
          <Link href="/">Carteira</Link>
          <Link href="/alertas">Alertas</Link>
          {admin && <Link href="/admin/municipios">Municípios</Link>}
          {admin && <Link href="/admin/usuarios">Usuários</Link>}
          {admin && <Link href="/admin/cargas">Cargas de dados</Link>}
        </nav>
        <span className="sub" style={{ margin: 0 }}>{usuario.nome} · {usuario.perfil}</span>
        <button className="sec" onClick={() => setTrocando(true)}>Trocar senha</button>
        <button className="sec" onClick={sair}>Sair</button>
      </header>
      <main>{permitido ? children : <div className="erro">Seu perfil não tem acesso a esta tela.</div>}</main>
    </UsuarioCtx.Provider>
  );
}
