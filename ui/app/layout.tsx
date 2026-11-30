import type { ReactNode } from "react";
import "./globals.css";

export const metadata = {
  title: "Resume tailor",
  description: "Build a one-page resume from your own notes, tailored to a job posting. Offline.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
