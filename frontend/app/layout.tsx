import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Asisten Akademik · AI Knowledge Management System",
  description: "Asisten AI untuk informasi akademik dan administrasi mahasiswa S1 Sistem Informasi Telkom University Jakarta.",
};

export const viewport: Viewport = {
  themeColor: "#b91c1c",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="id">
      <body className="min-h-screen bg-gray-50 text-gray-900 antialiased">{children}</body>
    </html>
  );
}