// EXIF 방향 보정 후 OCR 추가 회전 전의 사진 좌표 사용
// 경계 상자는 왼쪽·위·오른쪽·아래 순서로 오른쪽과 아래 경계 제외
export type PhotoRegion = {
  coordinate_space: "exif_transposed"
  image_size: [number, number]
  bbox: [number, number, number, number]
}

export type PercentRegion = {
  x: number
  y: number
  width: number
  height: number
}
