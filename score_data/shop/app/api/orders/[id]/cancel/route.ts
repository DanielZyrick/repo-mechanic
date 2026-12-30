import { NextResponse } from "next/server";
import { requireUser } from "@/lib/auth";
import { db } from "@/lib/db";

type Props = { params: Promise<{ id: string }> };

export async function POST(req: Request, { params }: Props) {
  const user = await requireUser();
  if (!user) return NextResponse.json({ error: "Please log in" }, { status: 401 });

  const { id } = await params;
  const order = await db.order.findFirst({ where: { id, userId: user.id } });
  if (!order) return NextResponse.json({ error: "Not found" }, { status: 404 });

  await db.$transaction([
    db.order.update({ where: { id: order.id }, data: { status: "cancelled" } }),
    db.product.update({ where: { id: order.productId }, data: { stock: { increment: order.quantity } } }),
  ]);
  return NextResponse.json({ status: "cancelled" });
}
