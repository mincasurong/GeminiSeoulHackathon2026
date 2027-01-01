"use client";

import React, { useMemo } from "react";
import { motion } from "framer-motion";
import { Crown, ArrowRight, Sparkles, Globe, Camera, CheckCircle2 } from "lucide-react";
import { Locale, LOCALE_OPTIONS, TRANSLATIONS } from "../lib/i18n";

interface OpeningScreenProps {
  locale: Locale;
  onChangeLocale: (locale: Locale) => void;
  onTryNow: () => void;
  onStartScan: () => void;
  onNext: () => void;
}

interface Particle {
  id: number;
  x: number;
  y: number;
  targetX: number;
  targetY: number;
  color: string;
  size: number;
  duration: number;
  delay: number;
}

const COLORS = ["#10B981", "#F59E0B", "#34D399", "#38BDF8", "#059669", "#FDE047"];

function pseudoRandom(seed: number): number {
  const next = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
  return next / 4294967296;
}

export default function OpeningScreen({
  locale,
  onChangeLocale,
  onTryNow,
  onStartScan,
  onNext,
}: OpeningScreenProps) {
  const t = TRANSLATIONS[locale];

  const particles = useMemo<Particle[]>(() => {
    const generated: Particle[] = [];
    for (let b = 0; b < 5; b++) {
      const cx = Number((15 + pseudoRandom(b * 31 + 7) * 70).toFixed(3));
      const cy = Number((15 + pseudoRandom(b * 59 + 13) * 50).toFixed(3));
      for (let i = 0; i < 10; i++) {
        const angle = (i * 36 * Math.PI) / 180;
        const dist = 35 + pseudoRandom(b * 101 + i * 17 + 3) * 50;
        generated.push({
          id: b * 100 + i,
          x: cx,
          y: cy,
          targetX: Number((cx + Math.cos(angle) * (dist / 10)).toFixed(3)),
          targetY: Number((cy + Math.sin(angle) * (dist / 10)).toFixed(3)),
          color: COLORS[(b + i) % COLORS.length],
          size: 4 + (i % 4) * 1.5,
          duration: 1.4 + (i % 3) * 0.4,
          delay: b * 0.3,
        });
      }
    }
    return generated;
  }, []);

  return (
    <div className="min-h-[100dvh] w-full max-w-full bg-gradient-to-b from-emerald-600 via-emerald-700 to-slate-950 text-white flex flex-col items-center justify-center p-3 sm:p-6 overflow-x-clip overflow-y-auto relative select-none">
      <div className="absolute inset-0 pointer-events-none overflow-hidden" aria-hidden="true">
        {particles.map((p) => (
          <motion.div
            key={p.id}
            initial={{ left: `${p.x}%`, top: `${p.y}%`, scale: 0, opacity: 1 }}
            animate={{
              left: `${p.targetX}%`,
              top: `${p.targetY}%`,
              scale: [0, 1.6, 0],
              opacity: [1, 0.85, 0],
            }}
            transition={{
              duration: p.duration,
              delay: p.delay,
              repeat: Infinity,
              repeatDelay: 2.5,
              ease: "easeOut",
            }}
            style={{
              backgroundColor: p.color,
              width: p.size,
              height: p.size,
              boxShadow: `0 0 12px ${p.color}`,
            }}
            className="absolute rounded-full"
          />
        ))}
      </div>

      <div className="relative z-10 max-w-md w-full text-center space-y-4 sm:space-y-5 bg-slate-950/55 backdrop-blur-xl border-2 border-b-4 border-white/25 p-5 sm:p-8 rounded-3xl shadow-2xl">
        <div className="flex items-center justify-center gap-1 bg-slate-950/50 border border-white/15 rounded-xl p-1">
          <Globe className="w-3.5 h-3.5 text-emerald-300 ml-1.5 mr-1" aria-hidden="true" />
          {LOCALE_OPTIONS.map((opt) => (
            <button
              key={opt.code}
              type="button"
              onClick={() => onChangeLocale(opt.code)}
              className={`px-2 py-1 rounded-lg text-[11px] font-mono font-bold transition-colors cursor-pointer ${
                locale === opt.code
                  ? "bg-amber-400 text-amber-950"
                  : "text-white/80 hover:text-white"
              }`}
              title={opt.native}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="relative mx-auto w-full max-w-[340px] rounded-2xl overflow-hidden border border-white/25 shadow-xl bg-slate-950">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/og-image.jpg"
            alt="GeminiSpace 3D Studio Preview"
            width={1200}
            height={630}
            className="w-full h-auto block object-cover"
          />
          <div className="absolute top-2 right-2 bg-amber-400 text-amber-950 px-2 py-0.5 rounded-full text-[10px] font-mono font-extrabold flex items-center gap-1 shadow">
            <Crown className="w-3 h-3" aria-hidden="true" />
            <span>3D STUDIO</span>
          </div>
        </div>

        <div className="space-y-2">
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-amber-400/20 border border-amber-400/40 text-amber-300 text-xs font-mono font-bold">
            <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{t.openingBadge}</span>
          </div>

          <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
            {t.openingTitle}
          </h1>

          <p className="text-xs sm:text-sm text-emerald-50 leading-relaxed">
            {t.openingSubtitle}
          </p>

          <div className="rounded-xl bg-emerald-400/15 border border-emerald-300/35 px-3 py-2 text-left space-y-1">
            <div className="flex items-center gap-1.5 text-[11px] font-bold text-emerald-200">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-300 shrink-0" aria-hidden="true" />
              <span>{t.openingInstantHint}</span>
            </div>
            <p className="text-[11px] text-emerald-50/90 leading-snug pl-5">
              {t.openingPreviewCaption}
            </p>
          </div>
        </div>

        <div className="space-y-2.5">
          <button
            type="button"
            onClick={onTryNow}
            className="w-full py-3.5 px-5 rounded-2xl bg-amber-400 hover:bg-amber-300 text-amber-950 font-extrabold text-sm sm:text-base tracking-wide shadow-xl shadow-amber-500/30 flex items-center justify-center space-x-2 border-b-4 border-amber-600 active:border-b-0 active:translate-y-0.5 transition-all cursor-pointer"
          >
            <span>{t.openingCta}</span>
            <ArrowRight className="w-5 h-5 shrink-0" aria-hidden="true" />
          </button>

          <button
            type="button"
            onClick={onStartScan}
            className="w-full py-3 px-5 rounded-2xl bg-white/15 hover:bg-white/25 text-white font-bold text-xs sm:text-sm border border-white/30 flex items-center justify-center space-x-2 transition-colors cursor-pointer"
          >
            <Camera className="w-4 h-4 text-emerald-300 shrink-0" aria-hidden="true" />
            <span>{t.openingUploadCta}</span>
          </button>

          <button
            type="button"
            onClick={onNext}
            className="text-xs font-semibold text-emerald-200 hover:text-white underline underline-offset-4 transition-colors cursor-pointer pt-0.5"
          >
            {t.openingAccountGuide}
          </button>
        </div>

        <div className="pt-1">
          <a
            href="https://mincasurong.github.io"
            target="_blank"
            rel="noopener noreferrer"
            className="text-[11px] font-bold text-emerald-200/80 hover:text-white transition-colors"
          >
            Developed by m9g &middot; mincasurong.github.io ↗
          </a>
        </div>
      </div>
    </div>
  );
}
