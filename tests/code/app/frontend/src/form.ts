export type FormState = "idle" | "sending";

export function renderForm(): string {
  return `<form><button type="submit">Submit booking</button></form>`;
}

export async function submitBooking(credits: number): Promise<Response> {
  return fetch("/bookings", { method: "POST", body: JSON.stringify({ credits }) });
}
