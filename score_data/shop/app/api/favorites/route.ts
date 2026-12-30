import { NextResponse } from "next/server";
import { requireUser } from "@/lib/auth";
import { db } from "@/lib/db";

export async function POST(req: Request) {
  const user = await requireUser();
  if (!user) return NextResponse.json({ error: "Please log in" }, { status: 401 });

  const { productId } = await req.json();
  if (typeof productId !== "string" || !(await db.product.findUnique({ where: { id: productId } }))) {
    return NextResponse.json({ error: "Not found" }, { status: 404 });
  }
  await db.favorite.createMany({ data: [{ userId: user.id, productId }], skipDuplicates: true });
  return NextResponse.json({ saved: true });
}
