"use client";

import { animate, useMotionValue, useMotionValueEvent, useReducedMotion } from "motion/react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

export const BACKGROUNDS = [
  { id: "checker", colour: null, key: "bgChecker" },
  { id: "white", colour: "#fbfbfb", key: "bgWhite" },
  { id: "black", colour: "#17181c", key: "bgBlack" },
  { id: "red", colour: "#b3112b", key: "bgRed" },
  { id: "navy", colour: "#1f2a4d", key: "bgNavy" },
  { id: "sand", colour: "#d9c7a7", key: "bgSand" },
] as const;
export type BackgroundId = (typeof BACKGROUNDS)[number]["id"];

const SHIRT =
  "M128 22 L168 6 Q200 44 232 6 L272 22 L374 76 L344 162 L300 146 L300 432 L100 432 L100 146 L56 162 L26 76 Z";

/**
 * The artwork on its background. Dragging the handle (or the arrow keys) compares the original (left) with the
 * result (right). On a garment colour the artwork sits on the chest of a shirt, at the size a print would have.
 */
export function Stage({ before, after, background }: { before: string; after: string; background: BackgroundId }) {
  const t = useTranslations("editor");
  const reduce = useReducedMotion();
  const pos = useMotionValue(100);
  const [value, setValue] = useState(100);
  useMotionValueEvent(pos, "change", (v) => setValue(v));
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // the one orchestrated moment: the result is pulled across the original, like film peeled off its backing
    if (reduce) pos.set(50);
    else void animate(pos, 50, { duration: 1.1, ease: [0.22, 1, 0.36, 1], delay: 0.15 });
  }, [after, pos, reduce]);

  const setFromPointer = (clientX: number) => {
    const r = box.current?.getBoundingClientRect();
    if (!r) return;
    pos.set(Math.min(100, Math.max(0, ((clientX - r.left) / r.width) * 100)));
  };

  const bg = BACKGROUNDS.find((b) => b.id === background)!;
  const images = (
    <div
      ref={box}
      className="relative h-full w-full touch-none select-none"
      onPointerDown={(e) => {
        (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
        setFromPointer(e.clientX);
      }}
      onPointerMove={(e) => e.buttons === 1 && setFromPointer(e.clientX)}
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- engine previews are dynamic, already sized */}
      <img
        src={before}
        alt={t("original")}
        className="absolute inset-0 h-full w-full object-contain"
        style={{ clipPath: `inset(0 ${100 - value}% 0 0)` }}
        draggable={false}
      />
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={after}
        alt={t("result")}
        className="absolute inset-0 h-full w-full object-contain"
        style={{ clipPath: `inset(0 0 0 ${value}%)` }}
        draggable={false}
      />
      <div aria-hidden className="pointer-events-none absolute inset-y-0" style={{ left: `${value}%` }}>
        <div className="absolute inset-y-0 -translate-x-1/2 border-l-2 border-magenta" />
        <div className="absolute top-1/2 grid size-9 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border-2 border-magenta bg-white shadow-md">
          <span className="flex gap-0.5">
            <span className="h-3 w-0.5 rounded bg-magenta" />
            <span className="h-3 w-0.5 rounded bg-magenta" />
          </span>
        </div>
      </div>
      <input
        type="range"
        min={0}
        max={100}
        value={Math.round(value)}
        onChange={(e) => pos.set(Number(e.target.value))}
        aria-label={t("compare")}
        className="absolute inset-x-0 bottom-0 h-6 cursor-ew-resize opacity-0 focus-visible:opacity-100"
      />
      <span className="pointer-events-none absolute left-3 top-3 rounded-full bg-ink/80 px-2.5 py-1 text-xs text-white">
        {t("original")}
      </span>
      <span className="pointer-events-none absolute right-3 top-3 rounded-full bg-magenta px-2.5 py-1 text-xs text-white">
        {t("result")}
      </span>
    </div>
  );

  if (!bg.colour) {
    return <div className="checker relative h-full min-h-[360px] w-full overflow-hidden rounded-2xl">{images}</div>;
  }
  return (
    <div className="relative grid h-full min-h-[360px] w-full place-items-center overflow-hidden rounded-2xl bg-[#eef0f3]">
      <div className="relative aspect-[400/440] h-[92%] max-h-full">
        <svg viewBox="0 0 400 440" className="absolute inset-0 h-full w-full drop-shadow-[0_18px_30px_rgb(29_34_51/0.25)]" aria-hidden>
          <path d={SHIRT} fill={bg.colour} stroke="rgb(0 0 0 / 0.12)" strokeWidth="2" />
          <path d="M168 6 Q200 44 232 6" fill="none" stroke="rgb(0 0 0 / 0.18)" strokeWidth="3" />
        </svg>
        <div className={cn("absolute left-[31%] top-[24%] h-[58%] w-[38%]")}>{images}</div>
      </div>
    </div>
  );
}
