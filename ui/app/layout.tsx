import type { ReactNode } from "react";
import "./globals.css";

export const metadata = {
  title: "Resume tailor",
  description: "Local, offline resume tailoring from a job posting",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
