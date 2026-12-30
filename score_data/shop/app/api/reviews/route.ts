import { NextResponse } from "next/server";
import { requireUser } from "@/lib/auth";
import { db } from "@/lib/db";

export async function POST(req: Request) {
  const user = await requireUser();
  if (!user) return NextResponse.json({ error: "Please log in" }, { status: 401 });

  const { productId, text } = await req.json();
  if (typeof text !== "string" || text.trim().length < 10 || text.length > 1000) {
    return NextResponse.json({ error: "Write 10 to 1000 letters" }, { status: 400 });
  }
  if (typeof productId !== "string" || !(await db.product.findUnique({ where: { id: productId } }))) {
    return NextResponse.json({ error: "Not found" }, { status: 404 });
  }
  // One review for each product. Sending it again changes the old one.
  await db.review.upsert({
    where: { userId_productId: { userId: user.id, productId } },
    update: { text: text.trim() },
    create: { userId: user.id, productId, text: text.trim() },
  });
  return NextResponse.json({ saved: true });
}
