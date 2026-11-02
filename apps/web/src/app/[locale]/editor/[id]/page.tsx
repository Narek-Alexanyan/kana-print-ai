import { setRequestLocale } from "next-intl/server";
import { Suspense } from "react";
import { Editor } from "@/components/editor/editor";
import { SiteHeader } from "@/components/site-header";

// The job id is only known at request time, so the whole route streams inside one Suspense boundary
// (Cache Components); the locale is set before anything translated renders.
async function EditorRoute({ params }: { params: Promise<{ locale: string; id: string }> }) {
  const { locale, id } = await params;
  setRequestLocale(locale);
  return (
    <>
      <SiteHeader />
      <main>
        <Editor id={id} />
      </main>
    </>
  );
}

export default function EditorPage({ params }: { params: Promise<{ locale: string; id: string }> }) {
  return (
    <Suspense fallback={<div className="h-16 border-b border-rule" />}>
      <EditorRoute params={params} />
    </Suspense>
  );
}
