"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, Check, Download, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Separator } from "@/components/ui/separator";
import { Switch } from "@/components/ui/switch";
import { Link, useRouter } from "@/i18n/navigation";
import { createVariant, getHealth, getJob, type Job, type Options } from "@/lib/api";
import { cn } from "@/lib/utils";
import { BACKGROUNDS, type BackgroundId, Stage } from "./stage";

export function Editor({ id }: { id: string }) {
  const t = useTranslations("editor");
  const job = useQuery({
    queryKey: ["job", id],
    queryFn: () => getJob(id),
    refetchInterval: (q) => (q.state.data && ["done", "failed"].includes(q.state.data.status) ? false : 700),
  });
  const [chosen, setBackground] = useState<BackgroundId | null>(null);
  const data = job.data;
  // light artwork (white ink designs) is shown on a black shirt until the user picks a background
  const palette = data?.result?.palette ?? [];
  const light = palette.length > 0 && palette.every((c) => (c[0] + c[1] + c[2]) / 3 > 200);
  const background: BackgroundId = chosen ?? (light ? "black" : "checker");

  return (
    <div className="mx-auto grid w-full max-w-[1500px] gap-4 px-4 py-4 sm:px-6 lg:h-[calc(100dvh-4rem)] lg:grid-cols-[minmax(0,1fr)_360px]">
      <section className="flex min-h-[420px] flex-col gap-3">
        <div className="flex items-center gap-3">
          <Button asChild variant="ghost" size="sm" className="gap-1.5 text-muted-foreground">
            <Link href="/">
              <ArrowLeft className="size-4" />
              {t("newImage")}
            </Link>
          </Button>
          {data?.result && (
            <p className="flex items-center gap-2 text-sm">
              <span className="size-2 rounded-full bg-magenta" aria-hidden />
              <span className="font-medium text-ink">
                {t(`routes.${data.result.route}` as "routes.R2_extract")}
              </span>
              <span className="text-muted-foreground">{t("seconds", { s: data.result.seconds.toFixed(1) })}</span>
            </p>
          )}
          {data?.status === "done" && (
            <div role="radiogroup" aria-label={t("background")} className="ml-auto flex items-center gap-1.5">
              {BACKGROUNDS.map((b) => (
                <button
                  key={b.id}
                  type="button"
                  role="radio"
                  aria-checked={background === b.id}
                  aria-label={t(b.key)}
                  title={t(b.key)}
                  onClick={() => setBackground(b.id)}
                  className={cn(
                    "size-7 rounded-full border border-black/15 transition-shadow",
                    b.colour ? "" : "checker",
                    background === b.id && "shadow-[0_0_0_2px_var(--paper),0_0_0_4px_var(--magenta)]",
                  )}
                  style={b.colour ? { background: b.colour } : undefined}
                />
              ))}
            </div>
          )}
        </div>
        <div className="relative flex-1">
          {data?.status === "done" && data.files ? (
            <Stage before={data.files.before} after={data.files.after} background={background} />
          ) : (
            <div className="checker grid h-full min-h-[360px] place-items-center rounded-2xl">
              <div className="flex flex-col items-center gap-3 rounded-2xl bg-white/90 px-8 py-6 text-center shadow-sm">
                {data?.status === "failed" || job.isError ? (
                  <>
                    <AlertTriangle className="size-7 text-destructive" />
                    <p className="label-condensed text-lg text-ink">{t("failed")}</p>
                    {data?.error && <p className="max-w-sm text-sm text-muted-foreground">{data.error}</p>}
                  </>
                ) : (
                  <>
                    <Loader2 className="size-7 animate-spin text-magenta" />
                    <p className="label-condensed text-lg text-ink">
                      {data?.status === "queued" ? t("queued") : t("running")}
                    </p>
                  </>
                )}
              </div>
            </div>
          )}
        </div>
      </section>
      <aside className="flex flex-col gap-5 overflow-y-auto rounded-2xl border border-rule bg-white p-5">
        {data?.status === "done" && data.result ? <Panel job={data} /> : <PanelSkeleton />}
      </aside>
    </div>
  );
}

function PanelSkeleton() {
  return (
    <div className="space-y-4" aria-hidden>
      {[0, 1, 2].map((i) => (
        <div key={i} className="space-y-2">
          <div className="h-4 w-24 rounded bg-muted" />
          <div className="h-10 rounded-lg bg-muted/70" />
        </div>
      ))}
    </div>
  );
}

function Panel({ job }: { job: Job }) {
  const t = useTranslations("editor");
  const tErr = useTranslations("errors");
  const router = useRouter();
  const res = job.result!;
  const health = useQuery({ queryKey: ["health"], queryFn: getHealth, staleTime: 60_000 });
  const [widthCm, setWidthCm] = useState(String(job.options.width_mm / 10));
  const [opts, setOpts] = useState<Options>(job.options);
  const [choke, setChoke] = useState<string>("");
  const [busy, setBusy] = useState(false);

  const cm = Number(widthCm.replace(",", "."));
  const validWidth = cm >= 0.5 && cm <= 200;
  const next: Options = { ...opts, width_mm: Math.round(cm * 100) / 10 };
  const dirty = JSON.stringify(next) !== JSON.stringify(job.options);
  const ratio = res.height_mm / res.width_mm;
  const pxWide = Math.round(((validWidth ? cm : 0) / 2.54) * 300);
  const hasEnclosed = res.decisions.some((d) => d.stage === "R2");

  const apply = async () => {
    if (!validWidth) return void toast.error(tErr("width"));
    setBusy(true);
    try {
      const id = await createVariant(job.id, next);
      router.push(`/editor/${id}`);
    } catch {
      setBusy(false);
      toast.error(tErr("generic"));
    }
  };

  const counts = new Map<string, number>();
  for (const c of res.changes) counts.set(c.kind, (counts.get(c.kind) ?? 0) + (c.count ?? 1));
  const files = job.files ?? {};

  return (
    <>
      <section className="space-y-3">
        <h2 className="label-condensed text-base text-ink">{t("size")}</h2>
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <Label htmlFor="w">{t("width")}</Label>
            <div className="flex items-center rounded-lg border border-input bg-white pr-3 focus-within:ring-2 focus-within:ring-magenta/40">
              <Input
                id="w"
                inputMode="decimal"
                value={widthCm}
                onChange={(e) => setWidthCm(e.target.value)}
                aria-invalid={!validWidth}
                className="border-0 shadow-none focus-visible:ring-0"
              />
              <span className="text-sm text-muted-foreground">cm</span>
            </div>
          </div>
          <div className="space-y-1.5">
            <span className="text-sm font-medium">{t("height")}</span>
            <p className="flex h-9 items-center rounded-lg bg-muted px-3 text-sm">
              {validWidth ? (cm * ratio).toFixed(1) : "—"} <span className="ml-1 text-muted-foreground">cm</span>
            </p>
          </div>
        </div>
        <p className="text-xs text-muted-foreground">
          {t("sizeInfo", { px: `${pxWide} × ${Math.round(pxWide * ratio)}` })}
        </p>
      </section>

      <Separator />

      <section className="space-y-4">
        <h2 className="label-condensed text-base text-ink">{t("options")}</h2>
        <div className="flex items-start justify-between gap-4">
          <div>
            <Label htmlFor="enhance">{t("enhance")}</Label>
            <p className="mt-1 text-xs text-muted-foreground">{t("enhanceHint")}</p>
          </div>
          <Switch id="enhance" checked={opts.enhance} onCheckedChange={(v) => setOpts({ ...opts, enhance: v })} />
        </div>
        <div className="flex items-center justify-between gap-4">
          <Label htmlFor="rmbg">{t("removeBg")}</Label>
          <Switch
            id="rmbg"
            checked={opts.remove_background}
            onCheckedChange={(v) => setOpts({ ...opts, remove_background: v })}
          />
        </div>
        <div className="space-y-2">
          <div className="flex items-start justify-between gap-4">
            <div>
              <Label htmlFor="outline">{t("outline")}</Label>
              <p className="mt-1 text-xs text-muted-foreground">{t("outlineHint")}</p>
            </div>
            <Switch
              id="outline"
              checked={opts.outline_mm > 0}
              onCheckedChange={(v) => setOpts({ ...opts, outline_mm: v ? 1 : 0 })}
            />
          </div>
          {opts.outline_mm > 0 && (
            <RadioGroup
              value={String(opts.outline_mm)}
              onValueChange={(v) => setOpts({ ...opts, outline_mm: Number(v) })}
              className="flex gap-4"
              aria-label={t("outlineWidth")}
            >
              {["0.5", "1", "2"].map((v) => (
                <div key={v} className="flex items-center gap-2">
                  <RadioGroupItem value={v} id={`outline-${v}`} />
                  <Label htmlFor={`outline-${v}`} className="font-normal">
                    {v} mm
                  </Label>
                </div>
              ))}
            </RadioGroup>
          )}
        </div>
        {hasEnclosed && (
          <div className="space-y-2 rounded-lg bg-accent/60 p-3">
            <p className="text-sm font-medium text-ink">{t("enclosed")}</p>
            <p className="text-xs text-muted-foreground">{t("enclosedHint")}</p>
            <RadioGroup
              value={opts.enclosed}
              onValueChange={(v) => setOpts({ ...opts, enclosed: v as Options["enclosed"] })}
              className="flex gap-4"
            >
              {(["keep", "transparent"] as const).map((v) => (
                <div key={v} className="flex items-center gap-2">
                  <RadioGroupItem value={v} id={`enc-${v}`} />
                  <Label htmlFor={`enc-${v}`} className="font-normal">
                    {v === "keep" ? t("enclosedKeep") : t("enclosedTransparent")}
                  </Label>
                </div>
              ))}
            </RadioGroup>
          </div>
        )}
        <Button className="w-full rounded-full" disabled={!dirty || busy || !validWidth} onClick={apply}>
          {busy ? <Loader2 className="size-4 animate-spin" /> : null}
          {busy ? t("applying") : t("apply")}
        </Button>
      </section>

      <Separator />

      <section className="space-y-2">
        <h2 className="label-condensed text-base text-ink">{t("changes")}</h2>
        {counts.size === 0 ? (
          <p className="text-sm text-muted-foreground">{t("noChanges")}</p>
        ) : (
          <ul className="space-y-1.5 text-sm">
            {[...counts].map(([kind, n]) => (
              <li key={kind} className="flex items-start gap-2">
                <Check className="mt-0.5 size-4 shrink-0 text-cyan" aria-hidden />
                <span>
                  {t.has(`kinds.${kind}` as "kinds.debris_removed") ? t(`kinds.${kind}` as "kinds.debris_removed") : kind}
                  {n > 1 && <span className="text-muted-foreground"> ({n})</span>}
                </span>
              </li>
            ))}
          </ul>
        )}
        {res.warnings.length > 0 && (
          <div className="mt-3 space-y-1.5 rounded-lg border border-[#f3c8a5] bg-[#fff6ee] p-3 text-sm">
            <p className="flex items-center gap-1.5 font-medium text-ink">
              <AlertTriangle className="size-4 text-[#c25e00]" aria-hidden />
              {t("warnings")}
            </p>
            {res.warnings.map((w) => (
              <p key={w.code} className="text-muted-foreground">
                {t.has(`warn.${w.code}` as "warn.bg_complex")
                  ? t(`warn.${w.code}` as "warn.small_source", { px: w.px ?? "" })
                  : w.text}
              </p>
            ))}
          </div>
        )}
      </section>

      <Separator />

      <section className="space-y-3">
        <h2 className="label-condensed text-base text-ink">{t("download")}</h2>
        <div className="grid gap-2">
          <DownloadButton href={files.result} label={t("png")} primary />
          {files.result_svg && <DownloadButton href={files.result_svg} label={t("svg")} />}
        </div>
        <div className="space-y-2 rounded-lg border border-rule p-3">
          <p className="text-sm font-medium text-ink">{t("choke")}</p>
          <p className="text-xs text-muted-foreground">{t("chokeHint")}</p>
          <RadioGroup value={choke} onValueChange={setChoke} className="flex gap-4" aria-label={t("choke")}>
            {["1", "2"].map((v) => (
              <div key={v} className="flex items-center gap-2">
                <RadioGroupItem value={v} id={`choke-${v}`} />
                <Label htmlFor={`choke-${v}`} className="font-normal">
                  {v} px
                </Label>
              </div>
            ))}
          </RadioGroup>
          {health.data && !health.data.tiff ? (
            <p className="text-xs text-muted-foreground">{t("tiffUnavailable")}</p>
          ) : (
            <DownloadButton
              href={choke ? `${files.tiff}?choke=${choke}` : undefined}
              label={choke ? t("tiff") : t("chokeRequired")}
            />
          )}
        </div>
      </section>
    </>
  );
}

function DownloadButton({ href, label, primary }: { href?: string; label: string; primary?: boolean }) {
  if (!href) {
    return (
      <Button variant="outline" className="w-full justify-start gap-2 rounded-full" disabled>
        <Download className="size-4" />
        {label}
      </Button>
    );
  }
  return (
    <Button
      asChild
      variant={primary ? "default" : "outline"}
      className={cn("w-full justify-start gap-2 rounded-full", primary && "bg-magenta text-white hover:bg-magenta/90")}
    >
      <a href={href} download>
        <Download className="size-4" />
        {label}
      </a>
    </Button>
  );
}
