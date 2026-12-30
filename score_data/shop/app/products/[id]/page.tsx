import { notFound } from "next/navigation";
import Checkout from "@/components/Checkout";
import ReviewForm from "@/components/ReviewForm";
import { db } from "@/lib/db";

export default async function ProductPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const product = await db.product.findUnique({ where: { id } });
  if (!product) notFound();
  return (
    <main>
      <h1>{product.name}</h1>
      <Checkout product={product} />
      <ReviewForm productId={product.id} />
    </main>
  );
}
