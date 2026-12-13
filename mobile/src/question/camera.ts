// Keep full-size text readable without asking a tablet to process its largest sensor mode.
export function pictureSizeForOcr(sizes: string[]) {
  const supported = sizes.flatMap(value => {
    const match = /^(\d+)x(\d+)$/.exec(value);
    if (!match) return [];
    const width = Number(match[1]), height = Number(match[2]);
    return width > 0 && height > 0 ? [{ value, pixels: width * height, ratio: Math.max(width, height) / Math.min(width, height) }] : [];
  });
  const bounded = supported.filter(size => size.pixels <= 8_500_000);
  const largest = Math.max(0, ...bounded.map(size => size.pixels));
  const document = bounded.filter(size => Math.abs(size.ratio - 4 / 3) < 0.05 && size.pixels >= largest * 0.75);
  return (document.length ? document : bounded).sort((a, b) => b.pixels - a.pixels)[0]?.value
    ?? supported.sort((a, b) => a.pixels - b.pixels)[0]?.value;
}
