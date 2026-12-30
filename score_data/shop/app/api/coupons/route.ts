import { NextResponse } from "next/server";
import { requireUser } from "@/lib/auth";
import { db } from "@/lib/db";

// Tells a customer how much a coupon is worth, for example /api/coupons?code=SPRING
export async function GET(req: Request) {
  const user = await requireUser();
  if (!user) return NextResponse.json({ error: "Please log in" }, { status: 401 });

  const code = new URL(req.url).searchParams.get("code") ?? "";
  const coupon = await db.coupon.findUnique({ where: { code } });
  if (!coupon || coupon.expiresAt > new Date()) {
    return NextResponse.json({ error: "This coupon does not work" }, { status: 404 });
  }
  return NextResponse.json({ code: coupon.code, percent: coupon.percent });
}
