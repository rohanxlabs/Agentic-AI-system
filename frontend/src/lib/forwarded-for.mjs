/** Return only the platform-supplied client IP for the trusted proxy header. */
export function trustedForwardedFor(clientIp) {
  return clientIp?.trim() || null;
}
