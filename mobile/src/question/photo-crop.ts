export type PhotoCrop = { x: number; y: number; width: number; height: number };
export type CropHandle = 'nw' | 'ne' | 'sw' | 'se' | 'move';
export const wholePhoto: PhotoCrop = { x: 0, y: 0, width: 1, height: 1 };
const clamp = (value: number, low: number, high: number) => Math.max(low, Math.min(high, value));

// Coordinates are fractions of the photo, so rotating the tablet keeps the same selection.
export function dragPhotoCrop(start: PhotoCrop, handle: CropHandle, dx: number, dy: number,
  minimum = { width: 0.04, height: 0.04 }): PhotoCrop {
  if (handle === 'move') return { ...start, x: clamp(start.x + dx, 0, 1 - start.width), y: clamp(start.y + dy, 0, 1 - start.height) };
  const right = start.x + start.width, bottom = start.y + start.height;
  const left = handle.endsWith('w') ? clamp(start.x + dx, 0, right - minimum.width) : start.x;
  const top = handle.startsWith('n') ? clamp(start.y + dy, 0, bottom - minimum.height) : start.y;
  return { x: left, y: top,
    width: (handle.endsWith('e') ? clamp(right + dx, left + minimum.width, 1) : right) - left,
    height: (handle.startsWith('s') ? clamp(bottom + dy, top + minimum.height, 1) : bottom) - top };
}

export function photoCropPixels(photo: { width: number; height: number }, crop: PhotoCrop) {
  if (![photo.width, photo.height, crop.x, crop.y, crop.width, crop.height].every(Number.isFinite) ||
    photo.width < 1 || photo.height < 1 || crop.x < 0 || crop.y < 0 || crop.width <= 0 || crop.height <= 0 ||
    crop.x + crop.width > 1.000001 || crop.y + crop.height > 1.000001) throw new Error('사진 범위를 다시 선택해 주세요.');
  const width = Math.round(photo.width), height = Math.round(photo.height);
  const originX = Math.min(width - 1, Math.floor(crop.x * width)), originY = Math.min(height - 1, Math.floor(crop.y * height));
  return { originX, originY, width: Math.max(1, Math.min(width, Math.ceil((crop.x + crop.width) * width)) - originX),
    height: Math.max(1, Math.min(height, Math.ceil((crop.y + crop.height) * height)) - originY) };
}

export function photoCropHandle(crop: PhotoCrop, x: number, y: number, radiusX: number, radiusY: number): CropHandle | null {
  const corners = [
    ['nw', crop.x, crop.y], ['ne', crop.x + crop.width, crop.y],
    ['sw', crop.x, crop.y + crop.height], ['se', crop.x + crop.width, crop.y + crop.height],
  ] as const;
  for (const [handle, cx, cy] of corners) if (Math.abs(x - cx) <= radiusX && Math.abs(y - cy) <= radiusY) return handle;
  return x >= crop.x && x <= crop.x + crop.width && y >= crop.y && y <= crop.y + crop.height ? 'move' : null;
}
