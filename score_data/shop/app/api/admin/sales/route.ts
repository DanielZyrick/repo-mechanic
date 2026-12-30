import { NextResponse } from "next/server";
import { requireAdmin } from "@/lib/auth";
import { db } from "@/lib/db";

// Sales of one day, for example /api/admin/sales?day=2026-03-15
export async function GET(req: Request) {
  if (!(await requireAdmin())) {
    return NextResponse.json({ error: "Admins only" }, { status: 403 });
  }
  const day = new Date(new URL(req.url).searchParams.get("day") ?? "");
  if (Number.isNaN(day.getTime())) {
    return NextResponse.json({ error: "Day is wrong" }, { status: 400 });
  }
  const orders = await db.order.findMany({
    where: { createdAt: { gte: day } },
    orderBy: { createdAt: "asc" },
  });
  const total = orders.reduce((sum, order) => sum + order.total, 0);
  return NextResponse.json({ count: orders.length, total });
}
