import type { Metadata, Viewport } from "next";
import { Inter, Newsreader } from "next/font/google";
import { Providers } from "./providers";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const newsreader = Newsreader({
  subsets: ["latin"],
  style: ["normal", "italic"],
  axes: ["opsz"],
  variable: "--font-newsreader",
});

// No title here: every page renders its own <title>. A layout title is a second <title> in <head>,
// and the browser shows whichever comes first, so pages would randomly read "Resume Changer".
export const metadata: Metadata = {
  description: "Fit your resume to each job. Every change is yours to accept, and nothing new is added without a flag.",
};

export const viewport: Viewport = { themeColor: "#f1f2f4" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${inter.variable} ${newsreader.variable}`}>
      <body className="min-h-dvh">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
