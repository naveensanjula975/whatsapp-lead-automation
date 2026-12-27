import type { Metadata } from "next";
import { Anek_Latin, Anek_Tamil, Noto_Sans_Sinhala, Stick_No_Bills } from "next/font/google";
import { headers } from "next/headers";
import type { ReactNode } from "react";

import { Providers } from "@/components/providers";

import "./globals.css";

const latin = Anek_Latin({ subsets: ["latin"], variable: "--font-anek", display: "swap" });
const tamil = Anek_Tamil({ subsets: ["tamil"], variable: "--font-anek-tamil", display: "swap" });
const sinhala = Noto_Sans_Sinhala({ subsets: ["sinhala"], variable: "--font-sinhala", display: "swap" });
// Designed in Sri Lanka. Google Fonts serves no Tamil subset, so Tamil headings use Anek Tamil.
const display = Stick_No_Bills({ subsets: ["latin", "sinhala"], variable: "--font-stick", display: "swap" });

export const metadata: Metadata = {
  title: { default: "LeadFlow AI", template: "%s | LeadFlow AI" },
  description: "Answer every WhatsApp enquiry from your Facebook and Instagram ads, and know which ads sell.",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Reading the nonce also makes every page render per request, which the policy requires.
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  const fonts = [latin, tamil, sinhala, display].map((font) => font.variable).join(" ");
  return (
    <html lang="en" className={fonts} suppressHydrationWarning>
      <body>
        <Providers nonce={nonce}>{children}</Providers>
      </body>
    </html>
  );
}
