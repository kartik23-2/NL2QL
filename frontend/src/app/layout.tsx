import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AI2BI — Conversational BI Engine",
  description: "Ask business questions and get validated PostgreSQL analytics, charts, and insights.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
