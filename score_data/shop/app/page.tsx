import Link from "next/link";
import Newsletter from "@/components/Newsletter";
import StoreFinder from "@/components/StoreFinder";
import { db } from "@/lib/db";

export const dynamic = "force-dynamic";

export default async function Home() {
  const products = await db.product.findMany({ orderBy: { name: "asc" }, take: 100 });
  return (
    <main>
      <h1>Shop</h1>
      {products.map((product) => (
        <Link key={product.id} href={`/products/${product.id}`}>
          {product.name}
        </Link>
      ))}
      <Newsletter />
      <StoreFinder />
    </main>
  );
}
