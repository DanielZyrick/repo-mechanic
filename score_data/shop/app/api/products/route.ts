import { NextResponse } from "next/server";
import { db } from "@/lib/db";

export async function GET() {
  const products = await db.product.findMany({ orderBy: { name: "asc" }, take: 100 });
  return NextResponse.json(products);
}

export async function POST(req: Request) {
  const { name, price, stock } = await req.json();
  if (typeof name !== "string" || !name.trim()) {
    return NextResponse.json({ error: "Name is missing" }, { status: 400 });
  }
  if (!Number.isInteger(price) || price < 0 || !Number.isInteger(stock) || stock < 0) {
    return NextResponse.json({ error: "Price or stock is wrong" }, { status: 400 });
  }
  const product = await db.product.create({ data: { name: name.trim(), price, stock } });
  return NextResponse.json(product, { status: 201 });
}
