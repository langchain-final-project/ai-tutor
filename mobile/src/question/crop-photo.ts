import { ImageManipulator, SaveFormat, type ImageRef } from 'expo-image-manipulator';
import type { PhotoAsset } from './api';
import { photoCropPixels, type PhotoCrop } from './photo-crop';

export async function cropPhoto(photo: PhotoAsset, selection: PhotoCrop): Promise<PhotoAsset> {
  const crop = photoCropPixels(photo, selection);
  if (!crop.originX && !crop.originY && crop.width === photo.width && crop.height === photo.height) return photo;
  const context = ImageManipulator.manipulate(photo.uri);
  let image: ImageRef | undefined;
  try {
    context.crop(crop);
    image = await context.renderAsync();
    const result = await image.saveAsync({ format: SaveFormat.JPEG, compress: 1, base64: false });
    return { uri: result.uri, width: result.width, height: result.height, mimeType: 'image/jpeg', fileName: `crop-${Date.now()}.jpg` };
  } finally { image?.release(); context.release(); }
}
