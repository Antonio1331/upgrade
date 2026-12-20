import type { ReactNode } from "react";
export const metadata = {
  title: "Upgrade Languages Academy",
  description: "Til markazi boshqaruvi",
};
export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="ru">
      <head>
    <link rel="icon" href="/ui/upgrade.svg" />
        <link rel="stylesheet" href="/ui/style.css" />
      </head>
      <body>{children}</body>
    </html>
  );
}
