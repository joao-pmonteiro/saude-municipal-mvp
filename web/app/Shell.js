"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { clearToken, getToken, setToken } from "@/lib/api";

/** Moldura das telas autenticadas: pede o token de API se não houver um salvo. */
export default function Shell({ children }) {
  const [token, setTok] = useState(null);
  const [pronto, setPronto] = useState(false);
  const [entrada, setEntrada] = useState("");

  useEffect(() => {
    setTok(getToken());
    setPronto(true);
  }, []);

  if (!pronto) return null;

  if (!token) {
    return (
      <main style={{ maxWidth: 420, paddingTop: 80 }}>
        <h1>Painel de gestão da saúde municipal</h1>
        <p className="sub">Informe o token de acesso da sua organização.</p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setToken(entrada.trim());
            setTok(entrada.trim());
          }}
          className="barra"
        >
          <input value={entrada} onChange={(e) => setEntrada(e.target.value)} placeholder="token" style={{ flex: 1 }} />
          <button type="submit">Entrar</button>
        </form>
        <p className="sub">Com os dados de demonstração, o token é <code>demo-token</code>.</p>
      </main>
    );
  }

  return (
    <>
      <header className="top">
        <span className="marca">Saúde Municipal</span>
        <nav>
          <Link href="/">Carteira</Link>
          <Link href="/alertas">Alertas</Link>
        </nav>
        <button
          className="sec"
          onClick={() => {
            clearToken();
            setTok(null);
          }}
        >
          Sair
        </button>
      </header>
      <main>{children}</main>
    </>
  );
}
