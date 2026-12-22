import type { Metadata } from "next";
import "./globals.css";
import { RoleProvider } from "@/components/role";
import { Shell } from "@/components/shell";

export const metadata: Metadata = {
  title: "Tally · Event finance",
  description: "Receipts read by Claude, checked by code, released by a person.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full">
        <RoleProvider>
          <Shell>{children}</Shell>
        </RoleProvider>
      </body>
    </html>
  );
}
