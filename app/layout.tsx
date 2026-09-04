import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  metadataBase: new URL(
    'https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site',
  ),
  title: '候安心｜智慧候診概念驗證版',
  description:
    '以模擬資料展示跨院所候診比較、動態叫號區間、隱私分層與有效隊列重建。',
  openGraph: {
    title: '候安心｜智慧候診概念驗證版',
    description: '競賽 Prototype：不是只看叫到幾號，而是知道還要等多久。',
    url: 'https://hou-anxin-yilan-demo.jimmy484002.chatgpt.site',
    siteName: '候安心',
    locale: 'zh_TW',
    type: 'website',
    images: [
      {
        url: '/og.png',
        width: 1200,
        height: 630,
        alt: '候安心｜智慧候診導航',
      },
    ],
  },
  twitter: {
    card: 'summary_large_image',
    title: '候安心｜智慧候診概念驗證版',
    description: '競賽 Prototype：不是只看叫到幾號，而是知道還要等多久。',
    images: ['/og.png'],
  },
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
