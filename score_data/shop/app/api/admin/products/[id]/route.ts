import { NextResponse } from "next/server";
import { requireAdmin } from "@/lib/auth";
import { db } from "@/lib/db";

type Props = { params: Promise<{ id: string }> };

export async function PATCH(req: Request, { params }: Props) {
  if (!requireAdmin()) {
    return NextResponse.json({ error: "Admins only" }, { status: 403 });
  }
  const { id } = await params;
  const { stock } = await req.json();
  if (!Number.isInteger(stock) || stock < 0) {
    return NextResponse.json({ error: "Stock is wrong" }, { status: 400 });
  }
  const { count } = await db.product.updateMany({ where: { id }, data: { stock } });
  if (count === 0) return NextResponse.json({ error: "Not found" }, { status: 404 });
  return NextResponse.json({ id, stock });
}
