const warmed = new Set<string>()

/** Decode neighbor JPEGs into the browser cache so the next frame can paint from memory. */
export function prefetchUrls(urls: string[]) {
  for (const url of urls) {
    if (!url || warmed.has(url)) continue
    warmed.add(url)
    const image = new Image()
    image.decoding = "async"
    image.src = url
  }
}
