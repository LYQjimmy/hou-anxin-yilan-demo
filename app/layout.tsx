import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: '候安心｜智慧候診導航',
  description: '以全模擬資料呈現跨院所候診比較、動態叫號區間與有效隊列重建的智慧醫療原型。',
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-Hant">
      <body>{children}</body>
    </html>
  );
}
