import { FileImage, FileType2, Layers } from "lucide-react";
import { useTranslations } from "next-intl";
import { setRequestLocale } from "next-intl/server";
import { use } from "react";
import { FilmDropzone } from "@/components/film-dropzone";
import { SiteHeader } from "@/components/site-header";

export default function Home({ params }: { params: Promise<{ locale: string }> }) {
  const { locale } = use(params);
  setRequestLocale(locale);
  const t = useTranslations("landing");

  const fixes = [
    { title: t("fix1Title"), body: t("fix1Body") },
    { title: t("fix2Title"), body: t("fix2Body") },
    { title: t("fix3Title"), body: t("fix3Body") },
  ];
  const outputs = [
    { icon: FileImage, ext: "PNG", text: t("outPng") },
    { icon: FileType2, ext: "SVG", text: t("outSvg") },
    { icon: Layers, ext: "TIFF", text: t("outTiff") },
  ];

  return (
    <>
      <SiteHeader />
      <main>
        <section className="mx-auto grid max-w-7xl items-center gap-10 px-4 py-12 sm:px-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:gap-16 lg:py-20">
          <div className="max-w-xl">
            <h1 className="display text-5xl text-ink sm:text-6xl lg:text-7xl">{t("title")}</h1>
            <p className="mt-6 max-w-[56ch] text-lg leading-relaxed text-muted-foreground">{t("lead")}</p>
          </div>
          <FilmDropzone />
        </section>

        <section aria-labelledby="fixes" className="border-t border-rule bg-white">
          <div className="mx-auto max-w-7xl px-4 py-14 sm:px-6">
            <h2 id="fixes" className="display text-3xl text-ink">
              {t("fixesTitle")}
            </h2>
            <div className="mt-8 grid gap-8 md:grid-cols-3 md:gap-0 md:divide-x md:divide-rule">
              {fixes.map((f) => (
                <div key={f.title} className="md:px-8 md:first:pl-0 md:last:pr-0">
                  <h3 className="label-condensed text-xl text-ink">{f.title}</h3>
                  <p className="mt-2 max-w-[48ch] leading-relaxed text-muted-foreground">{f.body}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section aria-labelledby="outputs" className="mx-auto max-w-7xl px-4 py-14 sm:px-6">
          <h2 id="outputs" className="display text-3xl text-ink">
            {t("outputsTitle")}
          </h2>
          <ul className="mt-8 grid gap-3 md:grid-cols-3">
            {outputs.map(({ icon: Icon, ext, text }) => (
              <li key={ext} className="flex items-center gap-4 rounded-xl border border-rule bg-white px-5 py-4">
                <span className="grid size-11 shrink-0 place-items-center rounded-lg bg-ink text-white">
                  <Icon className="size-5" aria-hidden />
                </span>
                <span>
                  <span className="label-condensed block text-ink">{ext}</span>
                  <span className="text-sm text-muted-foreground">{text}</span>
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-10 text-sm text-muted-foreground">{t("demoNote")}</p>
        </section>
      </main>
    </>
  );
}
