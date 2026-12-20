"use client";
import { useState, useEffect } from "react";
export default function Verify() {
  const [info, set] = useState<{
    name: string;
    level: string;
    date: string;
  } | null>(null);
  useEffect(() => {
    fetch(
      "/api/erp?code=" +
        location.pathname.split("/").pop() +
        "&key=" +
        new URLSearchParams(location.search).get("key"),
    )
      .then((r) => r.json())
      .then(set)
      .catch(() => set({ name: "", level: "", date: "" }));
  }, []);
  return (
    <main style={{ textAlign: "center", marginTop: "15vh" }}>
      <b>Upgrade Languages Academy</b>
      <h2>
        {!info
          ? "…"
          : info.name
            ? "Tasdiqlangan · Подлинный · Verified"
            : "Not found"}
      </h2>
      <h1>{info?.name}</h1>
      {info?.level} · {info?.date}
    </main>
  );
}
