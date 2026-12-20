import { NextRequest, NextResponse } from "next/server";
import { spawn } from "node:child_process";
import { db } from "@/db";
import { demos } from "@/db/schema";
import { createHash } from "node:crypto";
import { eq } from "drizzle-orm";

type Result = {
  data?: Record<string, unknown>;
  snapshot?: string;
  pdf?: string;
  name?: string;
  level?: string;
  date?: string;
};
function python(input: object): Promise<Result> {
  return new Promise((resolve, reject) => {
    const p = spawn("python3", ["preview.py"], {
      env: { ...process.env, PYTHONPATH: ".vendor" },
    });
    let output = "",
      error = "";
    p.stdout.setEncoding("utf8");
    p.stdout.on("data", (s) => (output += s));
    p.stderr.on("data", (s) => (error += s));
    p.on("error", reject);
    p.on("close", (code) => {
      try {
        if (code) throw Error(error);
        resolve(JSON.parse(output));
      } catch (e) {
        reject(e);
      }
    });
    p.stdin.on("error", reject);
    p.stdin.end(JSON.stringify(input));
  });
}
const uuid = /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i;
async function handle(req: NextRequest) {
  const q = req.nextUrl.searchParams,
    code = q.get("code");
  const key = (code ? q.get("key") : req.cookies.get("lingua")?.value) || "";
  const token = uuid.test(key) ? key : crypto.randomUUID();
  const digest = createHash("sha256").update(token).digest("hex");
  const id = code
    ? token
    : `${digest.slice(0, 8)}-${digest.slice(8, 12)}-${digest.slice(12, 16)}-${digest.slice(16, 20)}-${digest.slice(20, 32)}`;
  const role = q.get("role") || "superadmin";
  if (
    !["superadmin", "admin", "teacher", "student"].includes(role) ||
    (code && !uuid.test(code))
  )
    return new NextResponse(null, { status: 400 });
  const post = req.method === "POST";
  if (post && req.headers.get("sec-fetch-site") === "cross-site")
    return new NextResponse(null, { status: 403 });
  const form = post ? Object.fromEntries(await req.formData()) : null;
  return db.transaction(async (tx) => {
    const [row] = await tx
      .select()
      .from(demos)
      .where(eq(demos.id, id))
      .for("update");
    if (code && !row) return new NextResponse(null, { status: 404 });
    const url =
      code && q.get("pdf")
        ? `${req.headers.get("x-forwarded-proto") === "https" ? "https" : req.nextUrl.protocol.slice(0, -1)}://${req.headers.get("host")}/verify/${code}?key=${id}`
        : null;
    const result = await python({
      snapshot: row?.snapshot,
      role,
      form,
      code,
      url,
    });
    if (code) {
      if (result.pdf)
        return new NextResponse(Buffer.from(result.pdf, "base64"), {
          headers: { "Content-Type": "application/pdf" },
        });
      return NextResponse.json(result);
    }
    if (result.snapshot)
      await tx
        .insert(demos)
        .values({ id, snapshot: result.snapshot })
        .onConflictDoUpdate({
          target: demos.id,
          set: { snapshot: result.snapshot, updated: new Date() },
        });
    const res = NextResponse.json(
      { ...result.data, demo: id },
      { headers: { "Cache-Control": "no-store" } },
    );
    res.cookies.set("lingua", token, {
      httpOnly: true,
      sameSite: "lax",
      maxAge: 2592000,
    });
    return res;
  });
}
export { handle as GET, handle as POST };
