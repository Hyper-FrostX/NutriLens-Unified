export function revokeInactiveImagePreviewUrls(
  ownedUrls,
  activeUrl,
  revokeObjectURL,
) {
  for (const url of ownedUrls) {
    if (activeUrl instanceof Set ? activeUrl.has(url) : url === activeUrl) continue;
    revokeObjectURL(url);
    ownedUrls.delete(url);
  }
}
