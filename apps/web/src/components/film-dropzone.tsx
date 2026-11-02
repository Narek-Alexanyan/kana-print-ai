"use client";

import { Loader2, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useRouter } from "@/i18n/navigation";
import { ApiError, createJob } from "@/lib/api";
import { cn } from "@/lib/utils";

const MAX_BYTES = 40 * 1024 * 1024;
const TYPES = ["image/png", "image/jpeg", "image/webp"];

/** Upload area drawn as a sheet of DTF transfer film, with registration marks at the corners. */
export function FilmDropzone() {
  const t = useTranslations();
  const router = useRouter();
  const inputId = useId();
  const fileRef = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [widthCm, setWidthCm] = useState("25");

  const upload = useCallback(
    async (file: File | undefined) => {
      if (!file || busy) return;
      if (!TYPES.includes(file.type)) return void toast.error(t("errors.format"));
      if (file.size > MAX_BYTES) return void toast.error(t("errors.tooLarge"));
      const cm = Number(widthCm.replace(",", "."));
      if (!(cm >= 0.5 && cm <= 200)) return void toast.error(t("errors.width"));
      setBusy(true);
      try {
        const id = await createJob(file, Math.round(cm * 100) / 10);
        router.push(`/editor/${id}`);
      } catch (e) {
        setBusy(false);
        if (e instanceof ApiError && e.status === 413) toast.error(t("errors.tooLarge"));
        else if (e instanceof ApiError && (e.status === 400 || e.status === 415)) toast.error(t("errors.format"));
        else if (e instanceof ApiError && e.status >= 500) toast.error(t("errors.network"));
        else toast.error(t("errors.generic"));
      }
    },
    [busy, router, t, widthCm],
  );

  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      const file = Array.from(e.clipboardData?.files ?? []).find((f) => TYPES.includes(f.type));
      if (file) void upload(file);
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, [upload]);

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        void upload(e.dataTransfer.files[0]);
      }}
      className={cn(
        "checker relative rounded-2xl transition-[box-shadow] duration-200",
        over ? "shadow-[0_0_0_3px_var(--magenta)]" : "shadow-[0_1px_0_rgb(29_34_51/0.06),0_24px_48px_-24px_rgb(29_34_51/0.35)]",
      )}
    >
      <div className="film flex aspect-[4/3] min-h-[340px] flex-col items-center justify-center gap-5 rounded-2xl border border-rule px-6 text-center">
        <span className="reg-mark left-3 top-3"><span /></span>
        <span className="reg-mark right-3 top-3"><span /></span>
        <span className="reg-mark bottom-3 left-3"><span /></span>
        <span className="reg-mark bottom-3 right-3"><span /></span>

        <p className="display text-3xl text-ink sm:text-4xl">{t("landing.dropTitle")}</p>
        <div className="flex flex-col items-center gap-2">
          <Button
            size="lg"
            className="h-12 gap-2 rounded-full bg-magenta px-7 text-base text-white hover:bg-magenta/90"
            onClick={() => fileRef.current?.click()}
            disabled={busy}
          >
            {busy ? <Loader2 className="size-5 animate-spin" /> : <Upload className="size-5" />}
            {busy ? t("landing.uploading") : t("landing.chooseFile")}
          </Button>
          <p className="text-sm text-muted-foreground">{t("landing.pasteHint")}</p>
        </div>
        <input
          ref={fileRef}
          type="file"
          accept={TYPES.join(",")}
          className="sr-only"
          onChange={(e) => void upload(e.target.files?.[0])}
        />
        <div className="flex items-center gap-2 rounded-full border border-rule bg-white px-4 py-1.5">
          <Label htmlFor={inputId} className="text-sm font-normal text-muted-foreground">
            {t("landing.widthLabel")}
          </Label>
          <Input
            id={inputId}
            inputMode="decimal"
            value={widthCm}
            onChange={(e) => setWidthCm(e.target.value)}
            className="h-8 w-16 border-0 bg-transparent px-1 text-right text-base font-semibold shadow-none focus-visible:ring-0"
          />
          <span className="text-sm text-muted-foreground">{t("landing.cm")}</span>
        </div>
        <p className="text-xs text-muted-foreground">{t("landing.formats")}</p>
      </div>
    </div>
  );
}
