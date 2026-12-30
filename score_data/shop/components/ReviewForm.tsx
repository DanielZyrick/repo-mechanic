"use client";
import { useState } from "react";

export default function ReviewForm({ productId }: { productId: string }) {
  const [text, setText] = useState("");
  const [message, setMessage] = useState("");

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await fetch("/api/reviews", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ productId, text }),
      });
      setMessage("Your review is online.");
      setText("");
    } catch {
      setMessage("That did not work. Please try again.");
    }
  }

  return (
    <form onSubmit={handleSubmit}>
      <textarea required value={text} onChange={(e) => setText(e.target.value)} />
      <button type="submit">Send review</button>
      <p>{message}</p>
    </form>
  );
}
