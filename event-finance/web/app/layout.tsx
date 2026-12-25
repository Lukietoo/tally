import type { Metadata } from "next";
import { Public_Sans } from "next/font/google";
import "./globals.css";
import { RoleProvider } from "@/components/role";
import { Shell } from "@/components/shell";

const publicSans = Public_Sans({ variable: "--font-public-sans", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Tally",
  description: "Travel receipts for a hackathon, and the ones that need a second look.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${publicSans.variable} h-full antialiased`}>
      <body className="min-h-full">
        <RoleProvider>
          <Shell>{children}</Shell>
        </RoleProvider>
      </body>
    </html>
  );
}
