"use client";

import React, { useState } from "react";
import { createPortal } from "react-dom";
import {
  Bot,
  Building2,
  Check,
  Coffee,
  ExternalLink,
  Heart,
  Key,
  Loader2,
  Mail,
  Save,
  Sparkles,
  X,
} from "lucide-react";
import {
  api,
  type EmailDeliveryStatus,
  type SubscriptionTier,
  type WorkspaceInfo,
} from "../lib/api";
import { SUPPORT_MODAL_COPY, type Locale } from "../lib/i18n";
import type { UserProfile } from "../lib/googleAuth";

export const BUY_ME_A_COFFEE_URL = "https://buymeacoffee.com/mincasurong";

export interface SupportModalProps {
  isOpen: boolean;
  onClose: () => void;
  locale?: Locale;
  apiUrl?: string;
  onSave?: (url: string) => void;
  workspaceInfo?: WorkspaceInfo | null;
  userProfile?: UserProfile | null;
  onSelectTier?: (tier: SubscriptionTier) => void;
  onBillingSuccess?: (workspace: WorkspaceInfo, orderId: string) => void;
  onRequestGoogleLogin?: () => void;
  coffeeUrl?: string;
}

export default function SupportModal({
  isOpen,
  onClose,
  locale = "ko",
  apiUrl = "http://localhost:8080/nav2/follow_waypoints",
  onSave,
  workspaceInfo,
  userProfile,
  coffeeUrl = BUY_ME_A_COFFEE_URL,
}: SupportModalProps) {
  const [url, setUrl] = useState(apiUrl);
  const [showRosConfig, setShowRosConfig] = useState(false);
  const [org, setOrg] = useState("");
  const [contactEmail, setContactEmail] = useState(userProfile?.email || "");
  const [message, setMessage] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [inquiryNote, setInquiryNote] = useState<string | null>(null);
  const [inquiryErr, setInquiryErr] = useState<string | null>(null);
  const [emailDelivery, setEmailDelivery] = useState<EmailDeliveryStatus | null>(null);

  if (!isOpen || typeof document === "undefined") return null;

  const copy = SUPPORT_MODAL_COPY[locale] || SUPPORT_MODAL_COPY.en;
  const wsId = workspaceInfo?.workspace_id || "default";

  const handleInquirySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setInquiryNote(null);
    setInquiryErr(null);
    setEmailDelivery(null);

    const emailVal = (contactEmail || userProfile?.email || "").trim();
    if (!org.trim() || !emailVal.includes("@")) {
      setInquiryErr(copy.b2bValidationError);
      return;
    }
    setIsSending(true);
    try {
      const res = await api.submitB2bInquiry({
        name: userProfile?.name || emailVal.split("@")[0],
        email: emailVal,
        organization: org.trim(),
        team_size: "10-50",
        use_case: "Robotics Lab / Custom Spatial AI Partnership",
        message:
          message.trim() ||
          `${copy.b2bDefaultMessagePrefix} ${org.trim()}`,
        workspace_id: wsId,
      });
      setInquiryNote(res.message);
      setEmailDelivery(res.emailDelivery);
      setOrg("");
      setMessage("");
    } catch (err: unknown) {
      setInquiryErr(
        err instanceof Error ? err.message : copy.b2bGenericError
      );
    } finally {
      setIsSending(false);
    }
  };

  return createPortal(
    <div className="fixed inset-0 z-[110] flex items-center justify-center p-2.5 sm:p-4">
      <div
        className="fixed inset-0 bg-black/75 backdrop-blur-sm"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        data-testid="support-modal-dialog"
        className="relative z-[111] w-full max-w-2xl rounded-3xl bg-slate-900 border border-slate-700/80 shadow-2xl p-4 sm:p-6 max-h-[92dvh] overflow-y-auto overflow-x-hidden text-slate-100 space-y-5"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-2.5 pb-4 border-b border-slate-800">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-11 h-11 sm:w-14 sm:h-14 rounded-2xl bg-[#FFDD00] text-slate-950 flex items-center justify-center shrink-0 shadow-md">
              <Coffee className="w-6 h-6 sm:w-7 sm:h-7" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <div className="text-[11px] sm:text-xs font-black uppercase text-amber-400 flex items-center gap-1.5 flex-wrap">
                <Coffee className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>{copy.badge}</span>
              </div>
              <h2 className="text-base sm:text-xl font-black text-white mt-0.5 break-words">
                {copy.title}
              </h2>
              <p className="text-xs text-slate-400 mt-0.5 leading-relaxed break-words">
                {copy.subtitle}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label={copy.closeAriaLabel}
            className="min-h-[38px] min-w-[38px] rounded-xl inline-flex items-center justify-center text-slate-400 hover:text-white hover:bg-slate-800 shrink-0 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Coffee Treat Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {copy.treats.map((item) => (
            <a
              key={item.cups}
              href={coffeeUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="group min-w-0 rounded-2xl p-4 border border-slate-800 hover:border-amber-400 bg-slate-950/75 flex flex-col justify-between transition"
            >
              <div className="min-w-0">
                <div className="flex items-center justify-between gap-1">
                  <span className="text-xs font-mono font-black text-amber-400">
                    {item.cups}
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 text-[9px] font-black shrink-0">
                    {item.badge}
                  </span>
                </div>
                <div className="mt-2 text-sm font-black text-slate-100 leading-snug group-hover:text-amber-300 transition break-words">
                  {item.title}
                </div>
                <p className="mt-1.5 text-xs text-slate-400 leading-relaxed break-words">
                  {item.desc}
                </p>
              </div>
              <div className="mt-3 text-xs font-black text-amber-400 inline-flex items-center gap-1">
                <span>{copy.treatCta}</span>
                <ExternalLink className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              </div>
            </a>
          ))}
        </div>

        {/* Primary Buy Me a Coffee CTA Button */}
        <a
          href={coffeeUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="w-full min-h-[52px] px-4 sm:px-5 rounded-2xl bg-[#FFDD00] hover:bg-[#f5d200] text-slate-950 font-black text-sm sm:text-base inline-flex items-center justify-center gap-2 shadow-lg shadow-amber-500/20 transition text-center"
        >
          <Coffee className="w-5 h-5 shrink-0" aria-hidden="true" />
          <span>{copy.primaryCta}</span>
          <ExternalLink className="w-4 h-4 shrink-0" aria-hidden="true" />
        </a>

        <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1.5 text-[11px] text-slate-400 text-center">
          <span className="inline-flex items-center gap-1">
            <Heart className="w-3.5 h-3.5 text-rose-400 shrink-0" aria-hidden="true" />
            <span>{copy.trustVoluntary}</span>
          </span>
          <span className="inline-flex items-center gap-1">
            <Sparkles className="w-3.5 h-3.5 text-emerald-400 shrink-0" aria-hidden="true" />
            <span>{copy.trustServers}</span>
          </span>
        </div>

        {/* Optional Robotics Lab / Enterprise Partnership Contact */}
        <form
          onSubmit={handleInquirySubmit}
          className="rounded-2xl bg-slate-950/90 border border-slate-800 p-3.5 sm:p-4 space-y-2.5"
        >
          <div className="flex items-start sm:items-center gap-2 text-xs font-black text-slate-200">
            <Building2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5 sm:mt-0" aria-hidden="true" />
            <span className="break-words">{copy.b2bHeading}</span>
          </div>
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              type="text"
              value={org}
              onChange={(e) => setOrg(e.target.value)}
              placeholder={copy.b2bOrgPlaceholder}
              className="flex-1 min-w-0 min-h-[40px] px-3 rounded-xl bg-slate-900 border border-slate-700 text-xs text-slate-100"
            />
            <input
              type="email"
              value={contactEmail}
              onChange={(e) => setContactEmail(e.target.value)}
              placeholder={copy.b2bEmailPlaceholder}
              className="flex-1 min-w-0 min-h-[40px] px-3 rounded-xl bg-slate-900 border border-slate-700 text-xs text-slate-100"
            />
            <button
              type="submit"
              disabled={isSending}
              className="min-h-[40px] px-4 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-black shrink-0 inline-flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              {isSending ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : null}
              <span>{copy.b2bSubmitBtn}</span>
            </button>
          </div>
          <input
            type="text"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder={copy.b2bNotePlaceholder}
            className="w-full min-w-0 min-h-[36px] px-3 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200"
          />
          {inquiryErr && (
            <div className="text-xs text-red-300 break-words">{inquiryErr}</div>
          )}
          {inquiryNote && (
            <div className="text-xs font-semibold text-emerald-300 space-y-1.5 break-words">
              <div className="flex items-start gap-1">
                <Check className="w-3.5 h-3.5 shrink-0 mt-0.5" aria-hidden="true" />
                <span>{inquiryNote}</span>
              </div>
              {emailDelivery && !emailDelivery.sent && (
                <a
                  href={emailDelivery.mailtoUrl}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-bold text-xs"
                >
                  <Mail className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>
                    {copy.b2bMailtoFallbackPrefix} {emailDelivery.to}
                  </span>
                </a>
              )}
            </div>
          )}
        </form>

        {/* Collapsible ROS2 Nav2 Hardware Endpoint Settings */}
        <div className="rounded-2xl bg-slate-950/70 border border-slate-800/80 p-3.5 space-y-2.5">
          <button
            type="button"
            onClick={() => setShowRosConfig((v) => !v)}
            className="w-full flex items-center justify-between gap-2 text-left text-xs font-mono font-bold text-slate-300 hover:text-emerald-300 cursor-pointer"
          >
            <span className="inline-flex items-center gap-1.5 min-w-0 break-words">
              <Bot className="w-3.5 h-3.5 text-sky-400 shrink-0" aria-hidden="true" />
              <span>{copy.rosHeading}</span>
            </span>
            <span className="shrink-0">{showRosConfig ? "▾" : "▸"}</span>
          </button>

          {showRosConfig && (
            <div className="space-y-2.5 pt-1">
              <div className="flex flex-col sm:flex-row gap-2">
                <input
                  type="text"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  className="flex-1 min-w-0 rounded-xl px-3 py-2 font-mono text-xs bg-slate-900 border border-slate-700 text-slate-100"
                  placeholder="http://localhost:8080/nav2/follow_waypoints"
                />
                {onSave && (
                  <button
                    type="button"
                    onClick={() => {
                      onSave(url);
                      onClose();
                    }}
                    className="px-3.5 py-2 rounded-xl bg-sky-400 hover:bg-sky-300 text-slate-950 font-bold text-xs inline-flex items-center justify-center gap-1.5 cursor-pointer shrink-0"
                  >
                    <Save className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{copy.rosSaveBtn}</span>
                  </button>
                )}
              </div>
              <div className="text-[11px] font-mono text-slate-400 flex items-center gap-1.5 break-all">
                <Key className="w-3 h-3 text-emerald-400 shrink-0" aria-hidden="true" />
                <span>workspace_id={wsId}</span>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
