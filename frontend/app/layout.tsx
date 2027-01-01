import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  metadataBase: new URL("https://geminispace.mincasurong.com"),
  title: "GeminiSpace - 사진 8장으로 3D 디지털 트윈",
  description:
    "방 사진 8장으로 2D 평면도·CAD(SVG/DXF)·3DGS·NeRF 디지털 트윈과 ROS2 경로를 만드는 무료 공간 AI 스튜디오.",
  alternates: {
    canonical: "https://geminispace.mincasurong.com/",
  },
  openGraph: {
    title: "GeminiSpace - 사진 8장으로 3D 디지털 트윈",
    description:
      "방 사진 8장으로 2D 평면도·CAD(SVG/DXF)·3DGS·NeRF 디지털 트윈과 ROS2 경로를 만드는 무료 공간 AI 스튜디오.",
    url: "https://geminispace.mincasurong.com/",
    siteName: "GeminiSpace",
    locale: "ko_KR",
    images: [
      {
        url: "/og-image.jpg",
        width: 1200,
        height: 630,
        alt: "GeminiSpace 8 Photos to 3D Digital Twin",
      },
    ],
    type: "website",
  },
  twitter: {
    card: "summary_large_image",
    title: "GeminiSpace - 사진 8장으로 3D 디지털 트윈",
    description:
      "방 사진 8장으로 2D 평면도·CAD(SVG/DXF)·3DGS·NeRF 디지털 트윈과 ROS2 경로를 만드는 무료 공간 AI 스튜디오.",
    images: ["/og-image.jpg"],
  },
};

const STRUCTURED_DATA = {
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  name: "GeminiSpace (SPATIAL_OS)",
  url: "https://geminispace.mincasurong.com/",
  image: "https://geminispace.mincasurong.com/og-image.jpg",
  applicationCategory: "DesignApplication",
  operatingSystem: "Web",
  inLanguage: ["ko", "en", "ja", "zh", "es"],
  description:
    "방 사진 8장으로 2D 평면도·CAD(SVG/DXF)·3DGS·NeRF 디지털 트윈과 ROS2 경로를 만드는 무료 공간 AI 스튜디오.",
  offers: {
    "@type": "Offer",
    price: "0",
    priceCurrency: "KRW",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="ko">
      <body
        className={`${geistSans.variable} ${geistMono.variable} antialiased`}
      >
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(STRUCTURED_DATA) }}
        />
        {children}
      </body>
    </html>
  );
}
