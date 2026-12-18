/** Append the client address while preserving the upstream forwarding chain. */
export function appendForwardedFor(existing, clientIp) {
  const chain = existing?.trim();
  const client = clientIp?.trim();
  const value = [chain, client].filter(Boolean).join(", ");
  return value || null;
}
