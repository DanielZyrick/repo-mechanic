const mail = {
  url: "https://mail.example.com/send",
  apiKey: "made-up-mail-key-12345",
};

export async function sendOrderMail(to: string, orderId: string) {
  try {
    const res = await fetch(mail.url, {
      method: "POST",
      headers: { Authorization: `Bearer ${mail.apiKey}`, "Content-Type": "application/json" },
      body: JSON.stringify({ to, subject: "Your order", text: `Thank you for order ${orderId}.` }),
    });
    if (!res.ok) console.error("Order mail was refused", res.status);
  } catch (error) {
    console.error("Order mail was not sent", error);
  }
}
