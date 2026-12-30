import { NextResponse } from "next/server";
import { requireAdmin } from "@/lib/auth";
import { db } from "@/lib/db";

type Props = { params: Promise<{ id: string }> };

export async function PUT(req: Request, { params }: Props) {
  if (!(await requireAdmin())) {
    return NextResponse.json({ error: "Admins only" }, { status: 403 });
  }
  const { id } = await params;
  const { price } = await req.json();
  if (!Number.isInteger(price) || price < 0) {
    return NextResponse.json({ error: "Price is wrong" }, { status: 400 });
  }
  const { count } = await db.product.updateMany({ where: { id }, data: { price } });
  if (count === 0) return NextResponse.json({ error: "Not found" }, { status: 404 });
  return NextResponse.json({ id, price });
}
