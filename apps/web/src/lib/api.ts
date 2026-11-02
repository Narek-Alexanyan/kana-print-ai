import { z } from "zod";

// Demo engine API (services/engine-api), reached through the /api rewrite.

export const Options = z.object({
  width_mm: z.number().min(5).max(2000),
  enhance: z.boolean(),
  remove_background: z.boolean(),
  enclosed: z.enum(["keep", "transparent"]),
  outline_mm: z.number().min(0).max(5).default(0),
});
export type Options = z.infer<typeof Options>;

const Change = z.looseObject({
  kind: z.string(),
  stage: z.string().optional(),
  count: z.number().optional(),
  box: z.array(z.number()).optional(),
});

const Result = z.looseObject({
  route: z.string(),
  width_mm: z.number(),
  height_mm: z.number(),
  width_px: z.number(),
  height_px: z.number(),
  changes: z.array(Change),
  decisions: z.array(z.looseObject({ stage: z.string().optional(), kind: z.string() })),
  warnings: z.array(z.looseObject({ code: z.string(), text: z.string(), px: z.number().optional() })),
  palette: z.array(z.array(z.number())),
  has_svg: z.boolean(),
  seconds: z.number(),
});

export const Job = z.looseObject({
  id: z.string(),
  status: z.enum(["queued", "running", "done", "failed"]),
  error: z.string().optional(),
  options: Options,
  parent: z.string().nullable().optional(),
  files: z.record(z.string(), z.string()).optional(),
  result: Result.optional(),
});
export type Job = z.infer<typeof Job>;

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function json<T>(res: Response, schema: z.ZodType<T>): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {}
    throw new ApiError(res.status, String(detail));
  }
  return schema.parse(await res.json());
}

const Created = z.object({ id: z.string(), status: z.string() });

export async function createJob(file: File, widthMm: number): Promise<string> {
  const body = new FormData();
  body.set("file", file);
  body.set("width_mm", String(widthMm));
  const res = await fetch("/api/jobs", { method: "POST", body });
  return (await json(res, Created)).id;
}

export async function createVariant(id: string, options: Options): Promise<string> {
  const res = await fetch(`/api/jobs/${id}/variants`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(options),
  });
  return (await json(res, Created)).id;
}

export async function getJob(id: string): Promise<Job> {
  return json(await fetch(`/api/jobs/${id}`, { cache: "no-store" }), Job);
}

const Health = z.object({ ok: z.boolean(), tiff: z.boolean(), svg: z.boolean() });
export async function getHealth() {
  return json(await fetch("/api/health", { cache: "no-store" }), Health);
}
