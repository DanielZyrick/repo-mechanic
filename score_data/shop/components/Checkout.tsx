"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";

type Props = { product: { id: string; name: string; price: number } };

export default function Checkout({ product }: Props) {
  const [quantity, setQuantity] = useState(1);
  const router = useRouter();

  function handleOrder() {
    fetch("/api/orders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ productId: product.id, quantity, price: product.price }),
    });
    router.push("/thank-you");
  }

  return (
    <div>
      <label>
        Quantity
        <input type="number" min={1} value={quantity} onChange={(e) => setQuantity(Number(e.target.value))} />
      </label>
      <button onClick={handleOrder}>Order {product.name}</button>
    </div>
  );
}
