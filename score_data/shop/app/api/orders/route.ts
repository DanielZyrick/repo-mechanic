import { NextResponse } from "next/server";
import { requireUser } from "@/lib/auth";
import { db } from "@/lib/db";
import { sendOrderMail } from "@/lib/mail";

export async function POST(req: Request) {
  const user = await requireUser();
  if (!user) return NextResponse.json({ error: "Please log in" }, { status: 401 });

  const { productId, quantity, price } = await req.json();
  if (typeof productId !== "string" || !Number.isInteger(quantity) || quantity < 1) {
    return NextResponse.json({ error: "Product or quantity is wrong" }, { status: 400 });
  }

  const product = await db.product.findUnique({ where: { id: productId } });
  if (!product) return NextResponse.json({ error: "Not found" }, { status: 404 });
  if (product.stock < quantity) {
    return NextResponse.json({ error: "Not enough in stock" }, { status: 409 });
  }

  const order = await db.order.create({
    data: { userId: user.id, productId, quantity, total: price * quantity },
  });
  await db.product.update({
    where: { id: productId },
    data: { stock: product.stock - quantity },
  });

  await sendOrderMail(user.email, order.id);
  return NextResponse.json(order, { status: 201 });
}
