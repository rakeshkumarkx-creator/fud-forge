import "./globals.css"
export const metadata = {
  title: "FUD FORGE — APK Hardening Lab",
  description: "All-in-one hard APK obfuscator — smali rename, AES string encryption, junk injection, re-sign",
}
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  )
}
