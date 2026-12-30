import { NextResponse } from "next/server";
import { requireUser } from "@/lib/auth";
import { db } from "@/lib/db";

export async function PATCH(req: Request) {
  const user = await requireUser();
  if (!user) return NextResponse.json({ error: "Please log in" }, { status: 401 });

  const changes = await req.json();
  const updated = await db.user.update({ where: { id: user.id }, data: changes });
  return NextResponse.json({ name: updated.name, email: updated.email });
}
