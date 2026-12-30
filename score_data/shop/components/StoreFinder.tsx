"use client";
import { useEffect, useState } from "react";

type Store = { id: string; address: string };

// This key is made for the browser. The map service only accepts it from our own domain.
const url = `https://maps.example.com/stores?key=${process.env.NEXT_PUBLIC_MAPS_KEY}`;

export default function StoreFinder() {
  const [stores, setStores] = useState<Store[]>([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    fetch(url)
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error("Map service said no"))))
      .then(setStores)
      .catch(() => setFailed(true));
  }, []);

  if (failed) return <p>We can't show our stores right now.</p>;
  return (
    <ul>
      {stores.map((store) => (
        <li key={store.id}>{store.address}</li>
      ))}
    </ul>
  );
}
