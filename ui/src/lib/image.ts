/** Cached photographs often skip onLoad. Read natural size from the element itself. */
export function readNaturalSize(image: HTMLImageElement | null): { w: number; h: number } | null {
  if (!image || image.naturalWidth <= 0 || image.naturalHeight <= 0) return null
  return { w: image.naturalWidth, h: image.naturalHeight }
}
